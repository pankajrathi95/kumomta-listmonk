# Kumo Agency SaaS

**End-to-end agency multi-domain email platform** — not a hello-world demo.

One **box** = one dedicated stack for one agency:

| Layer | What |
|-------|------|
| **Dashboard** | `:3000` — orgs, domains, DNS verify, keys, messages, webhooks, billing, suppressions |
| **API** | `:8080` — JWT + Resend-like `POST /emails`, multi-tenant `/v1/*` |
| **Campaigns** | listmonk `:9000` |
| **MTA** | KumoMTA — real queues, DKIM, shaping |
| **Worker** | Webhooks + background DNS re-checks |

## Public entry (one port only)

**Open only:** [http://localhost:18000](http://localhost:18000)

| Path | Backend |
|------|---------|
| `/`, `/dashboard`, `/domains`, … | Next.js agency app |
| `/admin` | listmonk campaigns |
| `/v1/*`, `/emails`, `/docs` | SaaS API |

Next.js, API, and listmonk are **not** published on separate host ports anymore (that was confusing). Caddy is the product front door.

## Quick start

```bash
cd platform
cp .env.example .env
# set PUBLIC_IP if you have one; change all passwords
docker compose up -d --build
```

Open:

| URL | Purpose |
|-----|---------|
| http://localhost:18000 | **Agency dashboard** |
| http://localhost:18000/docs | OpenAPI |
| http://localhost:18000/admin | listmonk campaigns |

### Default login (bootstrap)

- Email: `admin@example.com`
- Password: `ChangeMeNow!123` (from `.env`)

Bootstrap also creates a **Demo Agency** org and prints an API key in `api` container logs (`docker compose logs api | grep bootstrap`).

## Agency workflow

1. **Sign in** (or **Create agency** for a new org on this box).
2. **Domains** → add client domains → set stream (`transactional` vs `marketing`).
3. Publish **SPF / DKIM / DMARC** shown in the UI.
4. Click **Verify DNS** until status is `verified`.
5. **API Keys** → create key → send mail:

```bash
curl -X POST http://localhost:18000/emails \
  -H "Authorization: Bearer re_..." \
  -H "Content-Type: application/json" \
  -d '{
    "from": "News <hello@clientdomain.com>",
    "to": ["you@example.com"],
    "subject": "Hello",
    "text": "from the agency box"
  }'
```

6. **Campaigns** → listmonk for lists/newsletters (SMTP should point at `kumod:2525` on the docker network).
7. **Webhooks** → receive signed `email.*` events.
8. **Billing** → plans are **per box** ($99 / $249 / $499 tiers). Stripe optional; without Stripe, plan upgrades apply limits immediately.

## What “per box” means

You sell **one VM/stack per agency** (this compose file).  
That agency adds **many domains** (clients/brands) inside the product.  
Price is monthly for the box (+ plan domain/send limits), not primarily per-message.

## Production

- Change every secret in `.env`.
- Set `PUBLIC_IP` and `KUMO_HELO_HOSTNAME`; configure Azure/cloud **PTR** and **outbound port 25**.
- Put TLS in front (Caddy `DOMAIN` + DNS).
- For true isolation between agencies, deploy **one compose stack per agency** (single-tenant boxes). Multi-org on one IP is supported for demos/teams but shares reputation.

## Architecture

```
Browser → web:3000 / caddy:80
         → api:8080  → postgres (saas)
                     → redis → worker (webhooks, DNS)
                     → kumod:8000 inject
listmonk → kumod:2525 SMTP
kumod    → Internet MX (same PUBLIC_IP)
```

## API surface (product)

| Endpoint | Auth | Purpose |
|----------|------|---------|
| `POST /v1/auth/register` | — | Create agency + owner |
| `POST /v1/auth/login` | — | JWT |
| `GET /v1/orgs/{id}` | JWT | Org + plan |
| `CRUD /v1/orgs/{id}/domains` | JWT | Multi-domain + DKIM |
| `POST .../domains/{id}/verify` | JWT | Live DNS check |
| `CRUD /v1/orgs/{id}/api-keys` | JWT | Keys |
| `CRUD /v1/orgs/{id}/webhooks` | JWT | Endpoints |
| `GET /v1/orgs/{id}/messages` | JWT | Message log |
| `CRUD suppressions` | JWT | Blocklist |
| `GET /v1/plans` + checkout | JWT | Billing |
| `POST /emails` | API key | Resend-compatible send |
| `GET /emails/{id}` | API key | Status |

## Develop without Docker (API only)

```bash
# postgres + redis running
cd platform/api
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg2://saas:saas@localhost:5432/kumo_saas
alembic upgrade head
uvicorn app.main:app --reload --port 8080
```
