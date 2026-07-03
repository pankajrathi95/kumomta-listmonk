# listmonk + KumoMTA live demo

Runs a full local stack so you can see campaign mail and bounce feedback end-to-end.

| Service | Host access | Credentials / notes |
|---------|-------------|---------------------|
| **listmonk UI** | http://localhost:9000 | `admin` / `adminpass` |
| **kumod SMTP** | `localhost:2525` | open relay **demo only** |
| **kumod HTTP** | http://localhost:8000 | metrics / admin API |
| **sink** | internal `sink:25` | hard-bounces local-parts containing `bounce` or `permfail` |
| **postgres** | internal | listmonk database |

```
listmonk --SMTP--> kumod --SMTP--> sink
                 |                   |
                 |  550 hard bounce  |
                 v                   |
            log Bounce  --HTTP POST /webhooks/bounce--> listmonk
```

## Start

```bash
cd examples/listmonk-docker
docker compose up -d

# Capture API token (printed at first install)
docker exec listmonk cat /shared-token/api_token.txt
# optional: write for compose/env
echo "LISTMONK_API_TOKEN=$(docker exec listmonk cat /shared-token/api_token.txt)" > .env
docker compose up -d --no-deps --force-recreate kumod
```

Open **http://localhost:9000** and log in as `admin` / `adminpass`.

In **Settings → SMTP** set host `kumod`, port `2525`, auth `none` (already on the docker network).

In **Settings → Bounces** enable bounce processing (and webhooks if you use other providers; Kumo uses the generic API).

Recommended custom headers (SMTP settings):

```json
[
  {"X-Listmonk-Campaign": "{{ .Campaign.UUID }}"},
  {"X-Listmonk-Subscriber": "{{ .Subscriber.UUID }}"}
]
```

## Quick bounce demo (without the UI)

Any address whose local-part contains `bounce` is rejected by the sink with `550`, which Kumo classifies and posts to listmonk:

```bash
# create a subscriber in the UI, or via API, then:
python3 - <<'PY'
import smtplib
from email.message import EmailMessage
msg = EmailMessage()
msg["From"] = "newsletter@example.com"
msg["To"] = "bounce-demo@example.com"  # must exist as a listmonk subscriber for blocklist action
msg["Subject"] = "bounce test"
msg.set_content("hello")
smtplib.SMTP("127.0.0.1", 2525).send_message(msg)
print("sent")
PY

# inspect bounces (API user token from /shared-token/api_token.txt)
TOKEN=$(docker exec listmonk cat /shared-token/api_token.txt)
curl -s -u "kumo:$TOKEN" http://127.0.0.1:9000/api/bounces | python3 -m json.tool | head
```

Successful path looks like:

1. Kumo `Reception` + `Bounce` (550 from sink)
2. Kumo webhook `Delivery` with `200 OK: {"data":true}` to listmonk
3. listmonk bounce row with `source: kumomta-demo` and subscriber **blocklisted**

## Policy pieces

- `policy/init.lua` — listmonk helper + route all mail to sink + TLS disabled for demo
- `policy/sink.lua` — local MX that hard-bounces `*bounce*` / `*permfail*`
- Mounts `assets/policy-extras/listmonk.lua` into the image (helper not in published image yet)

## Stop

```bash
docker compose down -v
```

## Production notes

This compose uses **open SMTP relay** and **wide HTTP trusted_hosts** for a laptop demo only.  
For real deployments: SMTP AUTH, tight `relay_hosts` / ACLs, TLS, and dedicated listmonk tenant/pool + shaping.
