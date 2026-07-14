#!/usr/bin/env bash
# Provision Azure resources for kumo-send (single VM + static public IP).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DEPLOY_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# ---- defaults (override via env) ----
LOCATION="${LOCATION:-eastus}"
RG="${RG:-kumo-send-rg}"
DNS_LABEL="${DNS_LABEL:-kumo-send-${RANDOM}}"
ADMIN_USER="${ADMIN_USER:-kumoadmin}"
VM_SIZE="${VM_SIZE:-Standard_B2s}"
SSH_KEY_PATH="${SSH_KEY_PATH:-$HOME/.ssh/id_ed25519.pub}"
# Reverse FQDN for PTR (must be a domain you control that points A→ this IP)
REVERSE_FQDN="${REVERSE_FQDN:-}"

if ! command -v az >/dev/null 2>&1; then
  echo "Azure CLI (az) is required. Install: brew install azure-cli" >&2
  exit 1
fi

if [[ ! -f "$SSH_KEY_PATH" ]]; then
  echo "SSH public key not found at $SSH_KEY_PATH" >&2
  echo "Generate one: ssh-keygen -t ed25519 -C 'kumo-send'" >&2
  exit 1
fi

echo "==> Checking Azure login..."
az account show >/dev/null || {
  echo "Not logged in. Run: az login" >&2
  exit 1
}

SUB=$(az account show --query id -o tsv)
echo "    subscription: $SUB"
echo "    location:     $LOCATION"
echo "    resource grp: $RG"
echo "    dns label:    $DNS_LABEL"
echo "    vm size:      $VM_SIZE"

echo "==> Creating resource group..."
az group create --name "$RG" --location "$LOCATION" -o none

CUSTOM_DATA=""
if [[ -f "$DEPLOY_DIR/azure/cloud-init.yaml" ]]; then
  CUSTOM_DATA=$(cat "$DEPLOY_DIR/azure/cloud-init.yaml")
fi

SSH_PUB=$(cat "$SSH_KEY_PATH")

echo "==> Deploying Bicep template..."
DEPLOY_OUT=$(az deployment group create \
  --resource-group "$RG" \
  --template-file "$DEPLOY_DIR/azure/main.bicep" \
  --parameters \
    location="$LOCATION" \
    dnsLabel="$DNS_LABEL" \
    adminUsername="$ADMIN_USER" \
    sshPublicKey="$SSH_PUB" \
    vmSize="$VM_SIZE" \
    customData="$CUSTOM_DATA" \
  --query properties.outputs -o json)

IP=$(echo "$DEPLOY_OUT" | jq -r .publicIpAddress.value)
FQDN=$(echo "$DEPLOY_OUT" | jq -r .fqdn.value)
VM=$(echo "$DEPLOY_OUT" | jq -r .vmName.value)

echo "==> Waiting for public IP allocation..."
for i in $(seq 1 30); do
  IP=$(az network public-ip show -g "$RG" -n kumo-send-pip --query ipAddress -o tsv 2>/dev/null || true)
  if [[ -n "$IP" && "$IP" != "null" ]]; then
    break
  fi
  sleep 2
done

echo "==> Provisioned"
echo "    VM:   $VM"
echo "    IP:   $IP"
echo "    FQDN: $FQDN"
echo "    SSH:  ssh ${ADMIN_USER}@${IP}"

if [[ -n "$REVERSE_FQDN" ]]; then
  echo "==> Setting reverse DNS (PTR) to ${REVERSE_FQDN}"
  # Azure requires the forward A record to already point at this IP.
  az network public-ip update \
    -g "$RG" \
    -n kumo-send-pip \
    --reverse-fqdn "${REVERSE_FQDN}." \
    -o none || echo "WARN: PTR set failed — point ${REVERSE_FQDN} A → ${IP} first, then re-run."
fi

STATE_FILE="$DEPLOY_DIR/.azure-state.env"
cat > "$STATE_FILE" <<STATE
RG=$RG
LOCATION=$LOCATION
PUBLIC_IP=$IP
FQDN=$FQDN
VM_NAME=$VM
ADMIN_USER=$ADMIN_USER
DNS_LABEL=$DNS_LABEL
STATE
echo "    state: $STATE_FILE"

echo
echo "IMPORTANT — Azure outbound SMTP (port 25):"
echo "  Many Azure subscriptions block outbound TCP/25 by default."
echo "  Open a support request: 'Remove SMTP block / outbound port 25'"
echo "  without this, remote MX delivery will fail."
echo
echo "Next:"
echo "  1. Wait ~2 min for cloud-init (docker install)"
echo "  2. ./deploy/scripts/bootstrap-remote.sh"
echo "  3. Configure DNS (SPF/DKIM/DMARC/PTR) — see deploy/README.md"
