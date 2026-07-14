#!/usr/bin/env bash
# Incremental deploy used by CI and local pushes.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DEPLOY="$ROOT/deploy"
STATE="$DEPLOY/.azure-state.env"

if [[ -f "$STATE" ]]; then
  # shellcheck disable=SC1090
  source "$STATE"
fi

HOST="${HOST:-${PUBLIC_IP:-${DEPLOY_HOST:-}}}"
USER="${USER:-${ADMIN_USER:-${DEPLOY_USER:-kumoadmin}}}"
SSH_KEY="${SSH_KEY:-${DEPLOY_SSH_KEY:-$HOME/.ssh/id_ed25519}}"
REMOTE_DIR="${REMOTE_DIR:-/opt/kumo-send}"

if [[ -z "$HOST" ]]; then
  echo "HOST / DEPLOY_HOST required" >&2
  exit 1
fi

echo "==> Deploying to ${USER}@${HOST}:${REMOTE_DIR}"

# Ensure multi-domain policy is generated
if [[ -x "$DEPLOY/scripts/sync-domains.sh" ]]; then
  (cd "$DEPLOY" && ./scripts/sync-domains.sh) || true
fi


rsync -az \
  -e "ssh -i ${SSH_KEY} -o StrictHostKeyChecking=accept-new" \
  --exclude '.azure-state.env' \
  --exclude '**/.env' \
  --exclude 'api/__pycache__' \
  --exclude 'policy/dkim/*.key' \
  --exclude 'policy/dkim/*.pub' \
  "$DEPLOY/" "${USER}@${HOST}:${REMOTE_DIR}/"

ssh -i "$SSH_KEY" "${USER}@${HOST}" "mkdir -p ${REMOTE_DIR}/assets/policy-extras"
rsync -az -e "ssh -i ${SSH_KEY}" \
  "$ROOT/assets/policy-extras/listmonk.lua" \
  "${USER}@${HOST}:${REMOTE_DIR}/assets/policy-extras/listmonk.lua"

ssh -i "$SSH_KEY" "${USER}@${HOST}" bash -s <<REMOTE
set -euo pipefail
cd ${REMOTE_DIR}
mkdir -p assets/policy-extras policy/dkim
cd compose
if [[ ! -f ../.env ]]; then
  echo "WARNING: no .env on server at ${REMOTE_DIR}/.env" >&2
  exit 1
fi
docker compose --env-file ../.env build api
docker compose --env-file ../.env up -d --remove-orphans
docker compose --env-file ../.env ps
REMOTE

echo "==> Deploy finished"
