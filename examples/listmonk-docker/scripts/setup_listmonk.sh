#!/usr/bin/env bash
# Configure listmonk for the Kumo demo: SMTP → kumod, bounce processing, test list+subscriber.
set -euo pipefail

BASE="${LISTMONK_URL:-http://127.0.0.1:9000}"
USER="${LISTMONK_ADMIN_USER:-admin}"
PASS="${LISTMONK_ADMIN_PASSWORD:-adminpass}"
AUTH=(-u "${USER}:${PASS}")

echo "==> Waiting for listmonk at ${BASE} ..."
for i in $(seq 1 60); do
  if curl -sf "${BASE}/" >/dev/null 2>&1; then
    echo "    listmonk is up"
    break
  fi
  sleep 2
  if [[ $i -eq 60 ]]; then
    echo "listmonk did not become ready" >&2
    exit 1
  fi
done

echo "==> Enabling bounce processing + SMTP pointing at kumod:2525"
# Fetch current settings, merge keys we care about.
# listmonk settings API: GET/PUT /api/settings
SETTINGS=$(curl -sf "${AUTH[@]}" "${BASE}/api/settings")

# Use python to patch JSON safely
PATCHED=$(LISTMONK_SETTINGS="$SETTINGS" python3 - <<'PY'
import json, os
s = json.loads(os.environ["LISTMONK_SETTINGS"])
# settings payload shape varies by version; usually under "data"
data = s.get("data", s)

# SMTP: one server entry to kumod (hostname on docker network)
# API often expects app.smtp / smtp as list of server configs
smtp = [{
    "uuid": "00000000-0000-0000-0000-000000000001",
    "enabled": True,
    "host": "kumod",
    "port": 2525,
    "auth_protocol": "none",
    "username": "",
    "password": "",
    "email_headers": [
        {"X-Listmonk-Campaign": "{{ .Campaign.UUID }}"},
        {"X-Listmonk-Subscriber": "{{ .Subscriber.UUID }}"},
    ],
    "max_conns": 5,
    "max_msg_retries": 2,
    "idle_timeout": "15s",
    "wait_timeout": "5s",
    "tls_type": "none",
    "tls_skip_verify": True,
    "hello_hostname": "",
}]

# try common keys
if isinstance(data, dict):
    if "smtp" in data:
        data["smtp"] = smtp
    elif "app" in data and isinstance(data["app"], dict):
        data["app"]["smtp"] = smtp
    else:
        data["smtp"] = smtp

    # bounce settings
    bounce = data.get("bounce") or {}
    if not isinstance(bounce, dict):
        bounce = {}
    bounce["enabled"] = True
    # soft/hard actions depend on version; keep minimal flags
    for key in ("count", "action"):
        pass
    data["bounce"] = bounce
    # some versions use nested keys
    data["enable_bounce_processing"] = True
    data["bounce.enabled"] = True

print(json.dumps({"data": data} if "data" in s else data))
PY
)

# PUT may require full settings body — try and show response
set +e
RESP=$(curl -sS -w "\n%{http_code}" "${AUTH[@]}" -X PUT "${BASE}/api/settings" \
  -H 'Content-Type: application/json' \
  -d "$PATCHED")
set -e
echo "$RESP" | tail -5

echo "==> Ensuring demo list exists"
# Create list if missing
LISTS=$(curl -sf "${AUTH[@]}" "${BASE}/api/lists")
echo "$LISTS" | head -c 200; echo

LIST_ID=$(echo "$LISTS" | python3 -c "import sys,json; d=json.load(sys.stdin); results=d.get('data',{}).get('results', d.get('data',[]));
print(results[0]['id'] if results else '')" 2>/dev/null || true)

if [[ -z "${LIST_ID}" ]]; then
  CREATE=$(curl -sf "${AUTH[@]}" -X POST "${BASE}/api/lists" \
    -H 'Content-Type: application/json' \
    -d '{"name":"Kumo Demo","type":"private","optin":"single","tags":["kumo"]}')
  echo "$CREATE"
  LIST_ID=$(echo "$CREATE" | python3 -c "import sys,json; print(json.load(sys.stdin)['data']['id'])")
fi
echo "    list id=${LIST_ID}"

echo "==> Adding subscribers (ok delivery + hard bounce)"
for EMAIL in "ok-user@example.com" "bounce-user@example.com"; do
  curl -sf "${AUTH[@]}" -X POST "${BASE}/api/subscribers" \
    -H 'Content-Type: application/json' \
    -d "{\"email\":\"${EMAIL}\",\"name\":\"${EMAIL}\",\"status\":\"enabled\",\"lists\":[${LIST_ID}]}" \
    && echo "    added ${EMAIL}" \
    || echo "    (may already exist) ${EMAIL}"
done

echo
echo "Setup complete."
echo "  UI:        ${BASE}  (${USER} / ${PASS})"
echo "  Kumo SMTP: localhost:2525"
echo "  Kumo HTTP: http://localhost:8000/metrics"
echo
echo "Next: open the UI, create a campaign to the 'Kumo Demo' list, or run scripts/send_test.sh"
