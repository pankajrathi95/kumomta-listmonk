# Kumo Send — Azure single-IP email platform

Resend-style transactional API + listmonk campaigns + KumoMTA delivery on **one Azure VM / one public IP**.

```
App / curl  ──Bearer──►  Caddy :443
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
         POST /emails   /admin/*     (TLS)
              │         listmonk
              ▼            │ SMTP
         kumo-send-api     │
              │ HTTP inject│
              ▼            ▼
            kumod  ──SMTP──►  Internet MX
              │
              └── bounce webhook ──► listmonk
```

## Listmonk UI (primary)

Open in a browser:

| URL | Purpose |
|-----|---------|
| **http://YOUR_PUBLIC_IP/** | Listmonk UI (via Caddy) |
| **http://YOUR_PUBLIC_IP/admin/login** | Admin login |
| http://YOUR_PUBLIC_IP:9000/ | Direct listmonk (backup port) |

Default credentials (from `deploy/.env` / `.credentials.txt`):

- User: `admin`
- Password: value of `LISTMONK_ADMIN_PASSWORD`

Campaigns send through KumoMTA (`SMTP host=kumod:2525` on the docker network).

The Resend-like API remains available at:

- `POST /emails`, `GET /domains`, `GET /docs`, `GET /healthz`

---

## What you get

| Surface | Purpose |
|---------|---------|
| `POST /emails` | Resend-like send API (`Authorization: Bearer re_...`) |
| `GET /domains` | Configured sending domains + DNS checklist |
| listmonk UI | Campaigns, subscribers, bounces (`/admin/` or `listmonk.$DOMAIN`) |
| KumoMTA | Queue, DKIM, shaping, real outbound SMTP |
| GitHub Actions | On push to `main` → rsync + `docker compose up` |

## Prerequisites

1. Azure subscription with credits (`az login`)
2. A domain you control (for sending + HTTPS)
3. **Outbound TCP/25 unblocked on Azure** (often requires a support ticket)
4. SSH key pair

### Azure SMTP port 25

Azure **blocks outbound port 25** on most subscriptions. Without an unblock, Kumo cannot deliver to remote MX hosts.

- Portal → Help + support → New request → *Technical* → *Virtual Network* → *Cannot send email (SMTP/Port 25)*
- Or use Enterprise Agreement / pay-as-you-go after approval

## Quick start

### 1. Configure secrets locally

```bash
cp deploy/compose/.env.example deploy/.env
# edit: DOMAIN, API_KEYS, passwords, ALLOWED_DOMAINS
```

### 2. Generate DKIM for your domain

```bash
./deploy/scripts/generate-dkim.sh yourdomain.com
# Publish the printed DNS records (SPF, DKIM, DMARC, A)
```

Update `ALLOWED_DOMAINS` and `KUMO_HELO_HOSTNAME` / `DOMAIN` in `deploy/.env`.

### 3. Provision Azure VM

```bash
brew install azure-cli   # once
az login
az account set --subscription "YOUR_SUB"

export LOCATION=eastus
export RG=kumo-send-rg
export DNS_LABEL=kumo-send-yourname   # globally unique
export REVERSE_FQDN=mail.yourdomain.com  # after A record exists
./deploy/azure/provision.sh
```

### 4. Point DNS

| Type | Name | Value |
|------|------|-------|
| A | `mail.yourdomain.com` | public IP from provision |
| TXT | `yourdomain.com` | `v=spf1 ip4:IP -all` |
| TXT | `kumo1._domainkey.yourdomain.com` | from generate-dkim.sh |
| TXT | `_dmarc.yourdomain.com` | `v=DMARC1; p=quarantine; ...` |

Then set PTR:

```bash
az network public-ip update -g kumo-send-rg -n kumo-send-pip \
  --reverse-fqdn mail.yourdomain.com.
```

### 5. Bootstrap the stack

```bash
./deploy/scripts/bootstrap-remote.sh
# after listmonk is up (via SSH tunnel or https://listmonk.DOMAIN):
ssh kumoadmin@IP 'cd /opt/kumo-send && docker compose -f compose/compose.yaml exec -T listmonk ...'
# or from laptop with port-forward:
# LISTMONK_ADMIN_PASSWORD=... ./deploy/scripts/setup-listmonk-smtp.sh
```

### 6. Send a test email

```bash
curl -X POST "https://mail.yourdomain.com/emails" \
  -H "Authorization: Bearer re_live_..." \
  -H "Content-Type: application/json" \
  -d '{
    "from": "Hello <hello@yourdomain.com>",
    "to": ["you@gmail.com"],
    "subject": "Kumo send works",
    "html": "<p>Hello from KumoMTA</p>",
    "text": "Hello from KumoMTA"
  }'
```

## CI/CD (push to main)

Add GitHub **repository secrets**:

| Secret | Value |
|--------|-------|
| `DEPLOY_HOST` | VM public IP or DNS |
| `DEPLOY_USER` | `kumoadmin` |
| `DEPLOY_SSH_KEY` | **Private** SSH key matching the VM |
| `DEPLOY_DOMAIN` | `mail.yourdomain.com` (optional health URL) |
| `DEPLOY_PATH` | `/opt/kumo-send` (optional) |

Workflow: `.github/workflows/deploy-azure.yml`  
Triggers on changes under `deploy/` (and listmonk helper) pushed to `main`.

The VM keeps its own `.env` and DKIM private keys (not overwritten by CI).

## API (Resend-compatible subset)

### `POST /emails`

```json
{
  "from": "Acme <hello@yourdomain.com>",
  "to": ["user@example.com"],
  "subject": "Welcome",
  "html": "<p>Hi</p>",
  "text": "Hi",
  "reply_to": "support@yourdomain.com",
  "headers": { "X-Entity-Ref-ID": "abc" }
}
```

Response:

```json
{
  "id": "uuid",
  "from": "hello@yourdomain.com",
  "to": ["user@example.com"],
  "created_at": "2026-..."
}
```

### `GET /domains`

Returns configured domains and recommended DNS records.

## Deliverability checklist

- [ ] SPF includes only this IP (`ip4:x.x.x.x`)
- [ ] DKIM `d=` aligns with From domain
- [ ] DMARC at least `p=quarantine` (progress to `reject`)
- [ ] PTR (rDNS) = EHLO hostname = A record
- [ ] Warm up: start low volume (shaping defaults are conservative)
- [ ] Google Postmaster Tools + Microsoft SNDS enrolled
- [ ] List-Unsubscribe on marketing mail (listmonk campaigns)
- [ ] Never open-relay: SMTP only on docker network

## Layout

```
deploy/
  api/                 # FastAPI Resend-like gateway
  azure/               # Bicep + provision.sh + cloud-init
  compose/             # docker compose + Caddy
  policy/              # Kumo Lua/TOML + DKIM keys
  scripts/             # bootstrap, deploy, dkim, listmonk SMTP
  .env                 # secrets (gitignored)
  README.md
```

## Teardown

```bash
az group delete -n kumo-send-rg --yes --no-wait
```


## Domain admin UI (configure in the browser)

Open **http://YOUR_PUBLIC_IP/manage**

1. Sign in with your send API key (`API_KEYS` from `.env` / `.credentials.txt`)
2. Set shared public IP + HELO/PTR hostname
3. **Add domain** for each brand (generates DKIM + DNS checklist)
4. Copy SPF/DKIM/DMARC into your DNS provider
5. Click **Apply to Kumo** so signing keys go live
6. Use those domains as From in listmonk campaigns or `POST /emails`

## Multi-domain support

One Azure IP sends for **many domains**. Each domain gets its own DKIM key and DNS; SPF and PTR share the same public IP.

### Register domains

```bash
./deploy/scripts/add-domain.sh domain1.com
./deploy/scripts/add-domain.sh domain2.com
./deploy/scripts/add-domain.sh brand3.io
./deploy/scripts/list-domains.sh
```

Updates: `policy/domains.json` (registry), per-domain DKIM keys, `dkim_data.toml`, `listener_domains.toml`, `ALLOWED_DOMAINS`, and API `GET /domains`.

```bash
./deploy/scripts/deploy-remote.sh
ssh kumoadmin@IP 'cd /opt/kumo-send/compose && docker compose --env-file ../.env up -d --force-recreate --no-deps kumod api'
```

### Send from any registered domain

API `From` can be `@domain1.com` or `@domain2.com`. Listmonk campaign From can use any registered domain.

```bash
curl -s -H "Authorization: Bearer $KEY" http://IP/domains | jq
```

| Shared | Per domain |
|--------|------------|
| Public IP, PTR/EHLO | SPF TXT, DKIM key+TXT, DMARC, optional mail.domain A |
