local mod = {}
local kumo = require 'kumo'
local typing = require 'policy-extras.typing'
local log_hooks = require 'policy-extras.log_hooks'
local utils = require 'policy-extras.policy_utils'

local Any, Map, Option, Record, String, Boolean, List, Number =
  typing.any,
  typing.map,
  typing.option,
  typing.record,
  typing.string,
  typing.boolean,
  typing.list,
  typing.number

--[[
Native [listmonk](https://listmonk.app/) integration for KumoMTA.

Listmonk already injects via SMTP (or a Messenger). This helper closes the loop
for deliverability by pushing permanent failures, OOB bounces, expirations, and
FBL complaints into listmonk's bounce webhook API:

  POST {url}/webhooks/bounce

so subscribers can be blocklisted/deleted per listmonk's Bounce settings.

## Minimal setup

```lua
local listmonk = require 'policy-extras.listmonk'

-- Call at top level of init.lua (before queues helper), outside event handlers.
listmonk:setup {
  url = 'http://127.0.0.1:9000',
  username = 'listmonk_api_user',
  password = 'listmonk_api_token',
}
```

## Listmonk side (required for campaign/subscriber attribution)

In Settings → SMTP → Custom headers (or per-campaign headers), add:

```json
[
  {"X-Listmonk-Campaign": "{{ .Campaign.UUID }}"},
  {"X-Listmonk-Subscriber": "{{ .Subscriber.UUID }}"}
]
```

Without these, bounces are still reported using the recipient email address.

Also enable Settings → Bounces → Enable bounce processing (and webhooks if you
use other providers; KumoMTA uses the generic `/webhooks/bounce` API).

See docs/userguide/integrations/listmonk.md
]]

-- Classifications that almost always mean "do not keep mailing this address"
local HARD_CLASSIFICATIONS = {
  InvalidRecipient = true,
  BadDomain = true,
  InactiveMailbox = true,
  InvalidSender = true,
  MessageExpired = true,
}

local DEFAULT_LOG_TYPES = {
  Bounce = true,
  AdminBounce = true,
  OOB = true,
  Feedback = true,
  Expiration = true,
  -- TransientFailure omitted by default: listmonk soft counts can still
  -- contribute to blocklisting depending on operator settings.
}

local ListmonkOptions = Record('ListmonkOptions', {
  -- Base URL of the listmonk instance (scheme + host[:port], no path required)
  url = String,
  -- HTTP basic auth for listmonk API / webhook endpoints
  username = String,
  password = String,
  -- log_hooks name → queue domain "{name}.log_hook"
  name = Option(String),
  -- source field sent to listmonk (appears in bounce records)
  source = Option(String),
  -- Header names captured from the original message into the log record
  campaign_uuid_header = Option(String),
  subscriber_uuid_header = Option(String),
  -- Extra headers to capture (in addition to campaign/subscriber)
  extra_headers = Option(List(String)),
  -- Override which log record types are forwarded
  log_types = Option(Map(String, Boolean)),
  -- Also forward TransientFailure as type=soft
  include_transient = Option(Boolean),
  -- Force all permanent failures to hard, all transients to soft (default true)
  -- When false, uses bounce_classification heuristics for hard/soft
  map_by_record_type = Option(Boolean),
  -- Retry / queue overrides for the webhook delivery queue
  queue_config = Option(Map(String, Any)),
  -- HTTP client timeout seconds (passed as duration string if set)
  timeout = Option(String),
  -- When true (default), 5xx from listmonk rejects as 400 so Kumo retries later
  retry_on_server_error = Option(Boolean),
  -- Optional shaping-friendly connection limits applied only if you also
  -- configure shaping for "{name}.log_hook" (documented, not auto-written)
  batch_size = Option(Number),
})

local function trim_slash(url)
  return (url:gsub('/+$', ''))
end

local function recipient_email(recipient)
  if type(recipient) == 'table' then
    -- multi-recipient: report first for attribution; listmonk API is per-sub
    if recipient[1] then
      return recipient_email(recipient[1])
    end
    if recipient.email then
      return recipient.email
    end
    return nil
  end
  if type(recipient) == 'string' and recipient ~= '' then
    return recipient
  end
  return nil
end

local function header_lookup(headers, name)
  if not headers or not name then
    return nil
  end
  -- headers may be exact-case or mixed depending on capture
  local v = headers[name]
  if v and v ~= '' then
    return v
  end
  local lower = name:lower()
  for k, val in pairs(headers) do
    if type(k) == 'string' and k:lower() == lower and val and val ~= '' then
      return val
    end
  end
  return nil
end

--- Decide listmonk bounce type: "hard" or "soft"
function mod.classify_bounce_type(log_record, map_by_record_type)
  local rtype = log_record.type
  if rtype == 'TransientFailure' then
    return 'soft'
  end
  if rtype == 'Feedback' then
    -- FBL complaints: treat as hard so listmonk blocklist settings apply
    return 'hard'
  end
  if map_by_record_type ~= false then
    -- Bounce / AdminBounce / OOB / Expiration → hard by default
    if
      rtype == 'Bounce'
      or rtype == 'AdminBounce'
      or rtype == 'OOB'
      or rtype == 'Expiration'
    then
      local class = log_record.bounce_classification
      if class and class ~= 'Uncategorized' and not HARD_CLASSIFICATIONS[class] then
        -- e.g. QuotaIssues sometimes soft-ish; listmonk only has hard/soft
        if class == 'QuotaIssues' or class == 'TransientFailure' then
          return 'soft'
        end
      end
      return 'hard'
    end
  end
  local class = log_record.bounce_classification
  if class and HARD_CLASSIFICATIONS[class] then
    return 'hard'
  end
  if rtype == 'Bounce' or rtype == 'AdminBounce' or rtype == 'OOB' then
    return 'hard'
  end
  return 'soft'
end

local function looks_like_uuid(s)
  -- RFC-style UUID; reject unexpanded templates like "{{ .Campaign.UUID }}"
  return type(s) == 'string'
    and s:match(
      '^%x%x%x%x%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%x%x%x%x%x%x%x%x$'
    ) ~= nil
end

function mod.build_payload(log_record, options)
  local campaign_hdr = options.campaign_uuid_header or 'X-Listmonk-Campaign'
  local subscriber_hdr = options.subscriber_uuid_header
    or 'X-Listmonk-Subscriber'
  local headers = log_record.headers or {}

  local email = recipient_email(log_record.recipient)
  local subscriber_uuid = header_lookup(headers, subscriber_hdr)
  local campaign_uuid = header_lookup(headers, campaign_hdr)

  -- Only forward well-formed UUIDs. listmonk returns HTTP 200 with data:true
  -- even when campaign/subscriber UUID is invalid/not found, but then does not
  -- create a usable bounce row (see bounces.go "not found" / invalid uuid).
  if not looks_like_uuid(subscriber_uuid) then
    subscriber_uuid = nil
  end
  if not looks_like_uuid(campaign_uuid) then
    campaign_uuid = nil
  end

  if not email and not subscriber_uuid then
    return nil, 'missing email and subscriber_uuid'
  end

  local bounce_type =
    mod.classify_bounce_type(log_record, options.map_by_record_type)

  local meta = {
    kumomta = {
      id = log_record.id,
      type = log_record.type,
      queue = log_record.queue,
      site = log_record.site,
      bounce_classification = log_record.bounce_classification,
      egress_pool = log_record.egress_pool,
      egress_source = log_record.egress_source,
      nodeid = log_record.nodeid,
      num_attempts = log_record.num_attempts,
      response = log_record.response,
      timestamp = log_record.timestamp,
      event_time = log_record.event_time,
    },
  }

  -- listmonk expects meta as a JSON *string* field in some API examples.
  local payload = {
    source = options.source or 'kumomta',
    type = bounce_type,
    meta = kumo.json_encode(meta),
  }
  if email then
    payload.email = email
  end
  if subscriber_uuid then
    payload.subscriber_uuid = subscriber_uuid
  end
  if campaign_uuid then
    payload.campaign_uuid = campaign_uuid
  end

  return payload
end

function mod:setup(options)
  local options = ListmonkOptions(options)
  local name = options.name or 'listmonk'
  local base_url = trim_slash(options.url)
  local bounce_url = base_url .. '/webhooks/bounce'
  local source = options.source or 'kumomta'
  local campaign_hdr = options.campaign_uuid_header or 'X-Listmonk-Campaign'
  local subscriber_hdr = options.subscriber_uuid_header
    or 'X-Listmonk-Subscriber'
  local retry_on_server_error = options.retry_on_server_error
  if retry_on_server_error == nil then
    retry_on_server_error = true
  end

  local log_types = {}
  utils.merge_into(DEFAULT_LOG_TYPES, log_types)
  if options.include_transient then
    log_types.TransientFailure = true
  end
  if options.log_types then
    log_types = {}
    utils.merge_into(options.log_types, log_types)
  end

  local headers_to_capture = {
    campaign_hdr,
    subscriber_hdr,
    'List-Unsubscribe',
    'List-Id',
  }
  if options.extra_headers then
    for _, h in ipairs(options.extra_headers) do
      table.insert(headers_to_capture, h)
    end
  end

  local hook_opts = {
    name = name,
    log_parameters = {
      headers = headers_to_capture,
    },
    queue_config = options.queue_config,
    batch_size = options.batch_size or 1,
    filter = function(msg, hook_name)
      local log_record = msg:get_meta 'log_record'
      if not log_record or not log_record.type then
        return true -- filter out
      end
      if not log_types[log_record.type] then
        return true
      end
      return false
    end,
    constructor = function(domain, tenant, campaign)
      local connection = {}
      local client = kumo.http.build_client {}
      local user = options.username
      local pass = options.password

      function connection:send(message)
        local log_record = message:get_meta 'log_record'
        if not log_record then
          -- Hook messages store JSON body as data; prefer meta, fall back to body
          local data = message:get_data()
          local ok, parsed = pcall(kumo.json_parse, data)
          if ok then
            log_record = parsed
          end
        end
        if not log_record then
          kumo.reject(500, 'listmonk hook: missing log_record')
        end

        local payload, err = mod.build_payload({
          id = log_record.id,
          type = log_record.type,
          recipient = log_record.recipient,
          queue = log_record.queue,
          site = log_record.site,
          bounce_classification = log_record.bounce_classification,
          egress_pool = log_record.egress_pool,
          egress_source = log_record.egress_source,
          nodeid = log_record.nodeid,
          num_attempts = log_record.num_attempts,
          response = log_record.response,
          timestamp = log_record.timestamp,
          event_time = log_record.event_time,
          headers = log_record.headers,
        }, {
          source = source,
          campaign_uuid_header = campaign_hdr,
          subscriber_uuid_header = subscriber_hdr,
          map_by_record_type = options.map_by_record_type,
        })

        if not payload then
          -- Nothing useful to report; accept and drop so we do not retry forever
          return string.format('listmonk skip: %s', err or 'no payload')
        end

        local body = kumo.json_encode(payload)
        local response = client
          :post(bounce_url)
          :header('Content-Type', 'application/json')
          :basic_auth(user, pass)
          :body(body)
          :send()

        local disposition = string.format(
          '%d %s: %s',
          response:status_code(),
          response:status_reason(),
          response:text()
        )

        if response:status_is_success() then
          return disposition
        end

        local code = response:status_code()
        if retry_on_server_error and code >= 500 then
          -- transient reject → retry later via queue
          kumo.reject(400, disposition)
        end
        -- permanent-ish client errors (auth, bad payload)
        kumo.reject(500, disposition)
      end

      function connection:close()
        client:close()
      end

      return connection
    end,
  }

  log_hooks:new(hook_opts)

  return {
    name = name,
    bounce_url = bounce_url,
    log_types = log_types,
  }
end

return mod
