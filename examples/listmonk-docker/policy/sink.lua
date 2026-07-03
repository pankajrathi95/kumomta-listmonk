-- Local SMTP sink: accepts most mail, hard-fails addresses with bounce/permfail
local kumo = require 'kumo'

local function resolve_docker_network()
  local MY_IPS = kumo.dns.lookup_addr(os.getenv 'HOSTNAME' or 'localhost')
  local DOCKER_NETWORK = string.match(MY_IPS[1], '^(.*)%.%d+$') .. '.0/24'
  return DOCKER_NETWORK
end

kumo.on('init', function()
  kumo.configure_accounting_db_path(os.tmpname())
  local DOCKER_NETWORK = resolve_docker_network()
  kumo.start_esmtp_listener {
    listen = '0.0.0.0:25',
    relay_hosts = { '0.0.0.0/0' },
    banner = 'listmonk-kumo demo sink',
  }
  kumo.start_http_listener {
    listen = '0.0.0.0:8000',
    trusted_hosts = { '127.0.0.1', '::1', DOCKER_NETWORK },
  }
  for _, name in ipairs { 'data', 'meta' } do
    kumo.define_spool {
      name = name,
      path = '/var/spool/kumomta/' .. name,
    }
  end
end)

kumo.on('smtp_server_message_received', function(msg)
  local recipient = msg:recipient().user
  if string.find(recipient, 'bounce') or string.find(recipient, 'permfail') then
    kumo.reject(550, '5.1.1 mailbox unavailable (demo hard bounce)')
  end
  -- otherwise accept and discard
  msg:set_meta('queue', 'null')
end)

kumo.on('get_queue_config', function(domain, tenant, campaign, routing_domain)
  if domain == 'null' then
    return kumo.make_queue_config {
      protocol = {
        custom_lua = {
          constructor = 'make_null_sink',
        },
      },
    }
  end
end)

kumo.on('make_null_sink', function()
  local conn = {}
  function conn:send(message)
    return '250 discarded'
  end
  return conn
end)
