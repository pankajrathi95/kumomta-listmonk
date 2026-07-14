#!/usr/bin/env bash
# Point listmonk SMTP at kumod and set public root URL.
set -euo pipefail

BASE="${LISTMONK_URL:-http://127.0.0.1:9000}"
API_USER="${LISTMONK_API_USER:-kumo}"
API_TOKEN="${LISTMONK_API_TOKEN:-}"
ROOT_URL="${LISTMONK_ROOT_URL:-$BASE}"

if [[ -z "$API_TOKEN" ]]; then
  echo "Set LISTMONK_API_TOKEN (API user token)" >&2
  exit 1
fi

AUTH=(-u "${API_USER}:${API_TOKEN}")

echo "==> Waiting for listmonk at ${BASE} ..."
for i in $(seq 1 60); do
  curl -sf "${BASE}/" >/dev/null 2>&1 && break
  sleep 2
done

SETTINGS=$(curl -sf "${AUTH[@]}" "${BASE}/api/settings")
PATCHED=$(LISTMONK_SETTINGS="$SETTINGS" ROOT_URL="$ROOT_URL" python3 - <<'PY'
import json, os
s = json.loads(os.environ["LISTMONK_SETTINGS"])
data = s.get("data", s)
root = os.environ["ROOT_URL"].rstrip("/")
smtp0 = {
    "name": "",
    "uuid": data.get("smtp", [{}])[0].get("uuid") or "00000000-0000-0000-0000-000000000001",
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
    "max_conns": 10,
    "max_msg_retries": 2,
    "msg_retry_delay": "10ms",
    "idle_timeout": "15s",
    "wait_timeout": "5s",
    "tls_type": "none",
    "tls_skip_verify": True,
    "hello_hostname": "",
    "from_addresses": [],
}
# keep other blocks disabled
rest = []
for block in (data.get("smtp") or [])[1:]:
    block = dict(block)
    block["enabled"] = False
    # drop masked passwords
    pw = block.get("password") or ""
    if set(pw) <= {"•", "*"} or pw.startswith("•"):
        block["password"] = ""
    rest.append(block)
data["smtp"] = [smtp0] + rest
data["app.root_url"] = root
data["app.logo_url"] = f"{root}/public/static/logo.svg"
data["bounce.enabled"] = True
# listmonk v6 UpdateSettings binds Settings directly (no data wrapper)
print(json.dumps(data))
PY
)

RESP=$(curl -sS -w "\n%{http_code}" "${AUTH[@]}" -X PUT "${BASE}/api/settings" \
  -H "Content-Type: application/json" \
  -d "$PATCHED")
echo "$RESP" | tail -3
echo "listmonk SMTP → kumod:2525, root_url=${ROOT_URL}"
