# listmonk integration

[listmonk](https://listmonk.app/) is a self-hosted newsletter and mailing-list
manager. KumoMTA is a natural SMTP backend for listmonk campaigns and
transactional mail.

This page describes **native** KumoMTA support:

1. **SMTP injection** — listmonk sends through KumoMTA (standard SMTP / AUTH).
2. **Bounce & complaint feedback** — `policy-extras.listmonk` posts permanent
   failures, OOB bounces, expirations, and FBL complaints into listmonk’s
   generic bounce webhook so lists stay clean.

```mermaid
flowchart LR
  LM[listmonk] -->|SMTP AUTH| K[KumoMTA]
  K -->|SMTP delivery| MX[Mailbox providers]
  K -->|POST /webhooks/bounce| LM
  MX -.->|4xx/5xx / FBL| K
```

## Prerequisites

* KumoMTA installed and able to deliver mail ([installation](../installation/overview.md)).
* Valid DNS for your sending domain: SPF, DKIM, PTR/rDNS, DMARC as appropriate.
* Bounce classification enabled (recommended) — see
  [Configuring Bounce Classification](../configuration/bounce.md).
* listmonk running with an API user (Settings → Users / API tokens).

## 1. Point listmonk SMTP at KumoMTA

In listmonk **Settings → SMTP**:

| Field | Suggested value |
|-------|-----------------|
| Host | Your KumoMTA hostname or private IP |
| Port | `25`, `587`, or your submission listener port |
| Auth protocol | `LOGIN` or `PLAIN` (matches your Kumo policy) |
| Username / password | Credentials validated by Kumo SMTP AUTH |
| HELLO (EHLO) hostname | Optional; identity is primarily set by Kumo egress |

Configure Kumo SMTP AUTH using
[`smtp_server_auth_plain`](../../reference/events/smtp_server_auth_plain.md)
(or your preferred auth event). Injection overview:
[SMTP Injection](../operation/smtpinjection.md).

### Recommended custom headers (listmonk → Kumo)

In **Settings → SMTP → Custom headers**, add:

```json
[
  {"X-Listmonk-Campaign": "{{ .Campaign.UUID }}"},
  {"X-Listmonk-Subscriber": "{{ .Subscriber.UUID }}"}
]
```

These headers are captured by the Kumo helper and sent back to listmonk on
bounce so campaign analytics and the correct subscriber are updated. Without
them, Kumo still reports bounces using the **recipient email** only.

Also ensure campaigns include one-click unsubscribe when sending bulk mail
(listmonk supports List-Unsubscribe generation). Kumo preserves these headers
on relay.

## 2. Native bounce feedback (`policy-extras.listmonk`)

### Enable bounce processing in listmonk

**Settings → Bounces**:

* Enable **bounce processing**
* Configure hard/soft/complaint thresholds and actions (e.g. hard → blocklist)
* You do **not** need a SES/SendGrid/Postmark provider toggle for Kumo — the
  helper uses the generic API:

  `POST /webhooks/bounce`

  with HTTP basic auth (API user + token).

### Configure KumoMTA

In `/opt/kumomta/etc/policy/init.lua` (or your policy tree), **before** the
queues helper is applied (same ordering rule as other log hooks):

```lua
local listmonk = require 'policy-extras.listmonk'

-- Top-level call (not inside an event handler)
listmonk:setup {
  -- Base URL of your listmonk instance
  url = 'http://127.0.0.1:9000',
  -- listmonk API user + token (HTTP basic auth)
  username = 'api_user',
  password = 'api_token_here',
  -- optional:
  -- name = 'listmonk',              -- log hook / queue name (default listmonk)
  -- source = 'kumomta',             -- stored in listmonk bounce "source"
  -- include_transient = false,      -- also report TransientFailure as soft
  -- campaign_uuid_header = 'X-Listmonk-Campaign',
  -- subscriber_uuid_header = 'X-Listmonk-Subscriber',
}
```

The helper:

* Registers a durable [log hook](../operation/webhooks.md) named `listmonk`
  (queue domain `listmonk.log_hook`)
* Forwards only relevant disposition types by default:
  `Bounce`, `AdminBounce`, `OOB`, `Feedback`, `Expiration`
* Maps them to listmonk `type` of `hard` or `soft`
* POSTs JSON to `{url}/webhooks/bounce` with basic auth
* Retries on listmonk 5xx (queue-backed webhook delivery)

### Traffic shaping for the webhook queue

Default shaping can throttle custom log-hook domains. Add an override, e.g. in
your shaping TOML:

```toml
['listmonk.log_hook']
mx_rollup = false
connection_limit = 20
max_deliveries_per_connection = 10000
max_connection_rate = "100/s"
```

If you set `name = 'my_listmonk'` in `setup`, use `['my_listmonk.log_hook']`.

### Payload mapping

| Kumo log `type` | listmonk `type` (typical) | Notes |
|-----------------|---------------------------|--------|
| `Bounce`, `AdminBounce`, `OOB` | `hard` (sometimes `soft` for quota-like classes) | Uses `bounce_classification` when present |
| `Expiration` | `hard` | Message aged out of the queue |
| `Feedback` (FBL/ARF) | `hard` | Complaint path — prefer blocklist in listmonk |
| `TransientFailure` | `soft` | Only if `include_transient = true` |

The JSON body matches listmonk’s bounce webhook:

* `email` and/or `subscriber_uuid`
* optional `campaign_uuid`
* `source` (default `kumomta`)
* `type` (`hard` \| `soft`)
* `meta` — JSON string with Kumo ids, SMTP response, classification, etc.

## 3. Deliverability checklist (listmonk + Kumo)

| Item | Why |
|------|-----|
| Dedicated campaign domain / subdomain | Isolates newsletter reputation from transactional |
| Dedicated IP pool / egress source for listmonk | Warm and shape independently |
| DKIM aligned with From domain | Bulk-sender auth requirements |
| One-click `List-Unsubscribe` | Gmail/Yahoo/Microsoft bulk requirements |
| Bounce feedback enabled (this helper) | Suppress bad addresses; protect reputation |
| Shaping / TSA for major mailbox providers | Avoid spikes and deferral storms |
| Prefer marketing vs transactional streams | Do not share fate across listmonk campaigns and app mail |

Example queue meta on SMTP reception (optional) so listmonk traffic uses a
dedicated tenant/pool:

```lua
kumo.on('smtp_server_message_received', function(msg)
  -- Set by successful smtp_server_auth_plain (see authz_id / authn_id meta)
  if msg:get_meta 'authn_id' == 'listmonk' then
    msg:set_meta('tenant', 'listmonk')
    msg:set_meta('campaign', 'newsletter')
  end
end)
```

Wire `tenant` / `campaign` into your
[sources / pools](../configuration/sendingips.md) and
[shaping](../configuration/trafficshaping.md) as usual.

## 4. Options reference

| Option | Required | Default | Description |
|--------|----------|---------|-------------|
| `url` | yes | | listmonk base URL (`http://host:9000`) |
| `username` | yes | | API username for basic auth |
| `password` | yes | | API token / password |
| `name` | no | `listmonk` | Log hook name |
| `source` | no | `kumomta` | `source` field in bounce API |
| `campaign_uuid_header` | no | `X-Listmonk-Campaign` | Header to read campaign UUID |
| `subscriber_uuid_header` | no | `X-Listmonk-Subscriber` | Header to read subscriber UUID |
| `extra_headers` | no | | Additional headers to capture into log records |
| `log_types` | no | see above | Map of log type → `true` to forward |
| `include_transient` | no | `false` | Also forward `TransientFailure` as soft |
| `map_by_record_type` | no | `true` | Prefer record type for hard/soft mapping |
| `queue_config` | no | log_hooks defaults | Retry settings for webhook queue |
| `retry_on_server_error` | no | `true` | Retry listmonk 5xx via Kumo queue |
| `batch_size` | no | `1` | Messages per webhook connection send |

## 5. Verify

1. Send a listmonk campaign (or campaign preview) to a known bad address or a
   sink that returns `550 5.1.1`.
2. Confirm a Kumo `Bounce` (or related) log record via `tailer`.
3. In listmonk **Bounces**, confirm a new entry with `source=kumomta`.
4. After threshold, confirm the subscriber is blocklisted/deleted per your
   listmonk bounce settings.

If webhooks fail, inspect the `listmonk.log_hook` scheduled/ready queues and
Kumo logs for HTTP status codes (401 = bad API credentials, connection errors =
URL/network).

## 6. What is not included

* Editing listmonk campaign content or subscriber DB from Kumo
* listmonk **Messenger** HTTP mode as a replacement for SMTP (SMTP is preferred)
* Automatic installation of listmonk (deploy listmonk separately)

## Related

* [Publishing Log Events Via Webhooks](../operation/webhooks.md)
* [Bounce classification](../configuration/bounce.md)
* [FBL / ARF](../configuration/fbl.md)
* [Mautic integration](mautic.md) (similar SMTP-first pattern)
* listmonk bounce API: <https://listmonk.app/docs/bounces/>
