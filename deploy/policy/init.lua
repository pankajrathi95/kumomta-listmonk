--[[
  Production KumoMTA policy for Azure single-IP deployment.
  - Listmonk bounce feedback
  - DKIM signing for configured domains
  - Real outbound SMTP (not demo sink)
  - Conservative shaping for new IP reputation
  - HTTP inject trusted only on docker network
]]

local kumo = require 'kumo'
local listmonk = require 'policy-extras.listmonk'
local dkim_sign = require 'policy-extras.dkim_sign'
local shaping = require 'policy-extras.shaping'
local sources = require 'policy-extras.sources'
local queue_module = require 'policy-extras.queue'
local listener_domains = require 'policy-extras.listener_domains'

local function resolve_docker_network()
  local status, ips =
    pcall(kumo.dns.lookup_addr, os.getenv 'HOSTNAME' or 'localhost')
  if status and ips and ips[1] then
    local prefix = string.match(ips[1], '^(.*)%.%d+$')
    if prefix then
      return prefix .. '.0/24'
    end
  end
  return '172.16.0.0/12'
end

local DOCKER_NETWORK = resolve_docker_network()
local HELO_HOSTNAME = os.getenv 'KUMO_HELO_HOSTNAME' or 'mail.localhost'

local function read_token()
  local from_env = os.getenv 'LISTMONK_API_TOKEN'
  if from_env and from_env ~= '' and from_env ~= 'placeholder' then
    return from_env
  end
  for _, path in ipairs {
    '/listmonk-token/api_token.txt',
    '/secrets/listmonk_api_token',
  } do
    local f = io.open(path, 'r')
    if f then
      local t = (f:read '*a' or ''):gsub('%s+', '')
      f:close()
      if t ~= '' then
        return t
      end
    end
  end
  return from_env or 'placeholder'
end

-- Bounce / FBL feedback into listmonk (top-level, before queue helpers)
listmonk:setup {
  url = os.getenv 'LISTMONK_URL' or 'http://listmonk:9000',
  username = os.getenv 'LISTMONK_API_USER' or 'kumo',
  password = read_token(),
  source = os.getenv 'LISTMONK_BOUNCE_SOURCE' or 'kumomta',
}

-- DKIM signing for From domains configured in dkim_data.toml
local dkim_signer = dkim_sign:setup {
  '/opt/kumomta/etc/policy/dkim_data.toml',
}

-- Single public IP egress + EHLO identity
sources:setup { '/opt/kumomta/etc/policy/sources.toml' }

-- Queue defaults (retry / max_age / pool)
queue_module:setup { '/opt/kumomta/etc/policy/queues.toml' }

-- Domains we are willing to originate mail for
kumo.on(
  'get_listener_domain',
  listener_domains:setup { '/opt/kumomta/etc/policy/listener_domains.toml' }
)

-- Provider-aware shaping (bundled defaults + local warm-up limits).
-- No TSA daemon on this single-node layout.
local shaper = shaping:setup_with_automation {
  publish = {},
  subscribe = {},
  extra_files = {
    '/opt/kumomta/etc/policy/shaping.toml',
  },
}

kumo.on('init', function()
  -- SMTP from listmonk / API network only — never a public open relay
  kumo.start_esmtp_listener {
    listen = '0.0.0.0:2525',
    hostname = HELO_HOSTNAME,
    relay_hosts = { '127.0.0.0/8', '::1', DOCKER_NETWORK },
  }

  -- HTTP inject / metrics: docker network + localhost only
  kumo.start_http_listener {
    listen = '0.0.0.0:8000',
    trusted_hosts = { '127.0.0.0/8', '::1', DOCKER_NETWORK },
  }

  for _, name in ipairs { 'data', 'meta' } do
    kumo.define_spool {
      name = name,
      path = '/var/spool/kumomta/' .. name,
    }
  end

  kumo.configure_local_logs {
    log_dir = '/var/log/kumomta',
    max_segment_duration = '30s',
    headers = {
      'Subject',
      'X-Listmonk-Campaign',
      'X-Listmonk-Subscriber',
      'X-Message-Id',
    },
  }

  kumo.configure_bounce_classifier {
    files = {
      '/opt/kumomta/share/bounce_classifier/iana.toml',
    },
  }

  shaper.setup_publish()
end)

-- Sign every accepted message (SMTP + HTTP inject)
kumo.on('smtp_server_message_received', function(msg)
  dkim_signer(msg)
end)

kumo.on('http_message_generated', function(msg)
  dkim_signer(msg)
end)
