#!/usr/bin/env bash
# Send two messages through Kumo (simulating listmonk SMTP) — one OK, one bounce.
set -euo pipefail

KUMO_SMTP_HOST="${KUMO_SMTP_HOST:-127.0.0.1}"
KUMO_SMTP_PORT="${KUMO_SMTP_PORT:-2525}"

send_one() {
  local to="$1"
  local subject="$2"
  python3 - "$to" "$subject" <<'PY'
import smtplib, sys
from email.message import EmailMessage
to, subject = sys.argv[1], sys.argv[2]
msg = EmailMessage()
msg["From"] = "newsletter@example.com"
msg["To"] = to
msg["Subject"] = subject
msg["X-Listmonk-Campaign"] = "11111111-1111-1111-1111-111111111111"
msg["X-Listmonk-Subscriber"] = "22222222-2222-2222-2222-222222222222"
msg.set_content("Hello from listmonk+Kumo demo.\n")
with smtplib.SMTP("127.0.0.1", 2525, timeout=30) as s:
    s.send_message(msg)
print(f"sent -> {to}")
PY
}

echo "Sending deliverable message..."
send_one "ok-user@example.com" "Kumo demo OK"

echo "Sending hard-bounce message (local-part contains 'bounce')..."
send_one "bounce-user@example.com" "Kumo demo BOUNCE"

echo "Done. Check:"
echo "  docker logs listmonk-kumod --tail 50"
echo "  curl -s -u admin:adminpass http://127.0.0.1:9000/api/bounces | python3 -m json.tool | head"
