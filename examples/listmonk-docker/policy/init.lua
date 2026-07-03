--[[
  KumoMTA policy for the listmonk + Kumo demo stack.
  - Accepts SMTP from listmonk (open to docker network)
  - Routes all outbound SMTP to the local "sink" container
  - Forwards bounce/FBL logs to listmonk via policy-extras.listmonk
]]
local kumo = require 'kumo'
local listmonk = require 'policy-extras.listmonk'

-- Resolve docker /24 from container hostname IP
local function resolve_docker_network()
  local MY_IPS = kumo.dns.lookup_addr(os.getenv 'HOSTNAME' or 'localhost')
  local DOCKER_NETWORK = string.match(MY_IPS[1], '^(.*)%.%d+$') .. '.0/24'
  return DOCKER_NETWORK
end

local DOCKER_NETWORK = resolve_docker_network()

-- Resolve listmonk API token: env wins, else shared install file
local function read_token()
  local from_env = os.getenv 'LISTMONK_API_TOKEN'
  if from_env and from_env ~= '' and from_env ~= 'placeholder' then
    return from_env
  end
  for _, path in ipairs {
    '/listmonk-token/api_token.txt',
    '/listmonk/api_token.txt',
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

-- Listmonk bounce feedback (must be top-level, before queue helpers matter)
listmonk:setup {
  url = os.getenv 'LISTMONK_URL' or 'http://listmonk:9000',
  username = os.getenv 'LISTMONK_API_USER' or 'kumo',
  password = read_token(),
  source = 'kumomta-demo',
}

kumo.on('init', function()
  kumo.start_esmtp_listener {
    listen = '0.0.0.0:2525',
    -- Demo only: open relay so host-published SMTP (Docker Desktop gateway) works.
    -- Do NOT use this in production — use AUTH + tight relay_hosts.
    relay_hosts = { '0.0.0.0/0' },
  }

  kumo.start_http_listener {
    listen = '0.0.0.0:8000',
    -- Demo: allow host metrics/kcli via Docker Desktop gateway too
    trusted_hosts = { '0.0.0.0/0' },
  }

  for _, name in ipairs { 'data', 'meta' } do
    kumo.define_spool {
      name = name,
      path = '/var/spool/kumomta/' .. name,
    }
  end

  kumo.configure_local_logs {
    log_dir = '/var/log/kumomta',
    max_segment_duration = '5s',
  }

  kumo.configure_bounce_classifier {
    files = {
      '/opt/kumomta/share/bounce_classifier/iana.toml',
    },
  }
end)

-- Route every real domain to the demo sink host (container name "sink")
kumo.on('get_queue_config', function(domain, tenant, campaign, routing_domain)
  if domain:match '%.log_hook$' then
    return
  end
  return kumo.make_queue_config {
    protocol = {
      smtp = {
        mx_list = { 'sink' },
      },
    },
  }
end)

-- Demo: plain SMTP to local sink. Always return a path (this event rejects nil).
kumo.on('get_egress_path_config', function(domain, source_name, site_name)
  return kumo.make_egress_path {
    enable_tls = 'Disabled',
    enable_mta_sts = false,
    enable_dane = false,
  }
end)
