#!/usr/bin/env bash
# Register a sending domain (multi-domain): DKIM + policy + ALLOWED_DOMAINS.
# Usage: ./scripts/add-domain.sh example.com
#        PUBLIC_IP=x.x.x.x HELO_HOSTNAME=mail.example.com ./scripts/add-domain.sh example.com
set -euo pipefail

DOMAIN="${1:-}"
SELECTOR="${SELECTOR:-kumo1}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REG="$ROOT/policy/domains.json"
DKIM_DIR="$ROOT/policy/dkim"
STATE="$ROOT/.azure-state.env"

if [[ -z "$DOMAIN" ]]; then
  echo "Usage: $0 example.com" >&2
  echo "  Add another: $0 other.com" >&2
  exit 1
fi

DOMAIN=$(echo "$DOMAIN" | tr '[:upper:]' '[:lower:]' | sed 's/^\s*//;s/\s*$//')
if [[ ! "$DOMAIN" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]]; then
  echo "Invalid domain: $DOMAIN" >&2
  exit 1
fi

# Optional state from prior Azure provision
if [[ -f "$STATE" ]]; then
  _ip=$(grep -E '^PUBLIC_IP=' "$STATE" 2>/dev/null | cut -d= -f2- || true)
  PUBLIC_IP="${PUBLIC_IP:-$_ip}"
fi
PUBLIC_IP="${PUBLIC_IP:-}"
# Single shared HELO/PTR for multi-domain on one IP (prefer env, else keep existing, else mail.<first>)
HELO_HOSTNAME="${HELO_HOSTNAME:-}"

mkdir -p "$DKIM_DIR"
if [[ ! -f "$REG" ]]; then
  echo '{"version":1,"public_ip":"","helo_hostname":"","domains":[]}' > "$REG"
fi

# Generate DKIM keypair
KEY="$DKIM_DIR/${DOMAIN}.key"
PUB="$DKIM_DIR/${DOMAIN}.pub"
if [[ ! -f "$KEY" ]]; then
  openssl genrsa -out "$KEY" 2048
  chmod 600 "$KEY"
  echo "Generated DKIM key: $KEY"
else
  echo "Reusing existing DKIM key: $KEY"
fi
openssl rsa -in "$KEY" -pubout -outform PEM 2>/dev/null \
  | grep -v 'PUBLIC KEY' | tr -d '\n' > "$PUB.tmp"
mv "$PUB.tmp" "$PUB"
PUB_B64=$(cat "$PUB")

# Upsert domain in registry
CREATED=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
python3 - "$REG" "$DOMAIN" "$SELECTOR" "$CREATED" "$PUBLIC_IP" "$HELO_HOSTNAME" <<'PY'
import json, sys
from pathlib import Path
path, domain, selector, created, public_ip, helo = sys.argv[1:7]
reg = json.loads(Path(path).read_text())
if public_ip:
    reg["public_ip"] = public_ip
# Shared HELO for all domains on one IP — set once, do not thrash on each add
if helo and not reg.get("helo_hostname"):
    reg["helo_hostname"] = helo
if not reg.get("helo_hostname"):
    reg["helo_hostname"] = f"mail.{domain}"
domains = reg.setdefault("domains", [])
found = False
for d in domains:
    if d.get("name", "").lower() == domain:
        d["selector"] = selector
        d["status"] = d.get("status") or "pending_dns"
        found = True
        break
if not found:
    domains.append({
        "name": domain,
        "selector": selector,
        "status": "pending_dns",
        "created_at": created,
        "region": "azure",
    })
Path(path).write_text(json.dumps(reg, indent=2) + "\n")
print("registered" if not found else "updated", domain)
PY

# Rebuild policy files
"$ROOT/scripts/sync-domains.sh"

IP_SHOW="${PUBLIC_IP:-YOUR_PUBLIC_IP}"
HELO_SHOW=$(python3 -c "import json;print(json.load(open('$REG')).get('helo_hostname') or 'mail.$DOMAIN')")

echo
echo "=========================================="
echo " Domain registered: ${DOMAIN}"
echo " Multi-domain list:"
python3 -c "import json;print('  '+'\n  '.join(d['name'] for d in json.load(open('$REG'))['domains']))"
echo "=========================================="
echo
echo "DNS for ${DOMAIN} (all domains share IP ${IP_SHOW}):"
echo
echo "1) SPF  TXT  ${DOMAIN}"
echo "   v=spf1 ip4:${IP_SHOW} -all"
echo
echo "2) DKIM TXT  ${SELECTOR}._domainkey.${DOMAIN}"
echo "   v=DKIM1; k=rsa; p=${PUB_B64}"
echo
echo "3) DMARC TXT  _dmarc.${DOMAIN}"
echo "   v=DMARC1; p=quarantine; rua=mailto:dmarc@${DOMAIN}; pct=100"
echo
echo "4) A record   mail.${DOMAIN} → ${IP_SHOW}  (optional per-domain branding)"
echo "5) PTR once   ${HELO_SHOW}. → ${IP_SHOW}  (one reverse DNS for the shared IP)"
echo
echo "Next:"
echo "  1) Publish the DNS records above"
echo "  2) Deploy: ./scripts/deploy-remote.sh"
echo "  3) On server restart kumod to load new DKIM:"
echo "       ssh ... 'cd /opt/kumo-send/compose && docker compose --env-file ../.env up -d --force-recreate --no-deps kumod api'"
echo "  4) Listmonk: Settings → From email can use any @${DOMAIN} address"
echo "  5) API: From: hello@${DOMAIN}  (ALLOWED_DOMAINS auto-updated)"
echo
echo "List all domains:  ./scripts/list-domains.sh"
