#!/usr/bin/env bash
# Copy deploy tree to the Azure VM and start the stack.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DEPLOY="$ROOT/deploy"
STATE="$DEPLOY/.azure-state.env"

if [[ -f "$STATE" ]]; then
  # shellcheck disable=SC1090
  source "$STATE"
fi

HOST="${HOST:-${PUBLIC_IP:-}}"
USER="${USER:-${ADMIN_USER:-kumoadmin}}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/id_ed25519}"
REMOTE_DIR="${REMOTE_DIR:-/opt/kumo-send}"

if [[ -z "$HOST" ]]; then
  echo "Set HOST or run azure/provision.sh first (.azure-state.env)" >&2
  exit 1
fi

if [[ ! -f "$DEPLOY/.env" ]]; then
  echo "Missing deploy/.env — copy from deploy/.env.example (or compose/.env.example) and edit" >&2
  exit 1
fi

# Inject PUBLIC_IP into .env if blank
if grep -q '^PUBLIC_IP=$' "$DEPLOY/.env" || ! grep -q '^PUBLIC_IP=' "$DEPLOY/.env"; then
  if grep -q '^PUBLIC_IP=' "$DEPLOY/.env"; then
    sed -i.bak "s|^PUBLIC_IP=.*|PUBLIC_IP=${HOST}|" "$DEPLOY/.env"
  else
    echo "PUBLIC_IP=${HOST}" >> "$DEPLOY/.env"
  fi
fi

# Align local EHLO before sync
if grep -q '^KUMO_HELO_HOSTNAME=' "$DEPLOY/.env"; then
  HELO=$(grep '^KUMO_HELO_HOSTNAME=' "$DEPLOY/.env" | cut -d= -f2-)
  if [[ -n "$HELO" && -f "$DEPLOY/policy/sources.toml" ]]; then
    sed -i.bak "s|ehlo_domain = \".*\"|ehlo_domain = \"${HELO}\"|" "$DEPLOY/policy/sources.toml"
  fi
fi

echo "==> Waiting for SSH ${USER}@${HOST} ..."
for i in $(seq 1 60); do
  if ssh -i "$SSH_KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=5 \
    "${USER}@${HOST}" 'echo ok' 2>/dev/null; then
    break
  fi
  sleep 5
  if [[ $i -eq 60 ]]; then
    echo "SSH not ready" >&2
    exit 1
  fi
done

echo "==> Waiting for docker on remote..."
for i in $(seq 1 60); do
  if ssh -i "$SSH_KEY" "${USER}@${HOST}" 'docker info >/dev/null 2>&1'; then
    break
  fi
  sleep 5
  if [[ $i -eq 60 ]]; then
    echo "Docker not ready (cloud-init still running?)" >&2
    exit 1
  fi
done

echo "==> Syncing files to ${REMOTE_DIR}..."
ssh -i "$SSH_KEY" "${USER}@${HOST}" "sudo mkdir -p ${REMOTE_DIR} && sudo chown ${USER}:${USER} ${REMOTE_DIR}"

rsync -az --delete \
  -e "ssh -i ${SSH_KEY}" \
  --exclude '.azure-state.env' \
  --exclude 'api/__pycache__' \
  --exclude '**/.git' \
  "$DEPLOY/" "${USER}@${HOST}:${REMOTE_DIR}/"

# Refresh listmonk helper from repo root
ssh -i "$SSH_KEY" "${USER}@${HOST}" "mkdir -p ${REMOTE_DIR}/assets/policy-extras"
rsync -az -e "ssh -i ${SSH_KEY}" \
  "$ROOT/assets/policy-extras/listmonk.lua" \
  "${USER}@${HOST}:${REMOTE_DIR}/assets/policy-extras/listmonk.lua"

ssh -i "$SSH_KEY" "${USER}@${HOST}" bash -s <<REMOTE
set -euo pipefail
cd ${REMOTE_DIR}
cp -f .env compose/.env 2>/dev/null || true
mkdir -p policy/dkim
echo "==> Building API image & starting stack..."
cd compose
docker compose --env-file ../.env build api
docker compose --env-file ../.env up -d
docker compose --env-file ../.env ps
REMOTE

echo
echo "Bootstrap complete."
echo "  API:      http://${HOST}/healthz  (or https://\$DOMAIN after DNS)"
echo "  Listmonk: http://${HOST}/admin/  (or listmonk.\$DOMAIN)"
echo "  Send test:"
echo "    curl -X POST https://\$DOMAIN/emails \\"
echo "      -H \"Authorization: Bearer \$API_KEY\" \\"
echo "      -H 'Content-Type: application/json' \\"
echo "      -d '{\"from\":\"hello@example.com\",\"to\":[\"you@example.com\"],\"subject\":\"hi\",\"text\":\"hello\"}'"
