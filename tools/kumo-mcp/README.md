# kumo-mcp

Model Context Protocol (MCP) server for **[KumoMTA](https://kumomta.com)**.

Exposes kumod and tsa-daemon **HTTP APIs** (the same surface `kcli` uses, plus inject and metrics) as MCP tools so any MCP-capable LLM client can:

- read Prometheus metrics and delivery summaries
- inject / send mail via HTTP
- list and manage admin bounces and suspends
- rebind, inspect queues/messages, ready-queue states
- bump config epoch (runtime reload trigger)
- query TSA shaping / bounce / suspend automation state

## Important: what “config” means

KumoMTA configuration is primarily **Lua policy files on disk**. There is **no** full CRUD HTTP API for arbitrary policy. This MCP v1 supports:

| Supported | Not in v1 |
|-----------|-----------|
| All kumod admin HTTP endpoints that `kcli` uses | Editing `init.lua` / policy files on disk |
| `GET /metrics`, `GET /metrics.json` | WebSocket traces (`kcli top`, trace-smtp-*) |
| `POST /api/inject/v1` | Proxy-server specific ops |
| `POST /api/admin/bump-config-epoch` (reload trigger) | |
| TSA shaping.toml + bounce/suspend views | |

After you change policy files out-of-band, call **`bump_config_epoch`** so the node re-evaluates config.

## Install

From the monorepo (recommended while developing):

```bash
cd tools/kumo-mcp
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Requires **Python 3.10+** (the official `mcp` package does not support 3.9). On macOS with an older system Python:

```bash
# example: Homebrew
/opt/homebrew/bin/python3.14 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Environment

| Variable | Default | Purpose |
|----------|---------|---------|
| `KUMO_MCP_ENDPOINT` or `KUMO_KCLI_ENDPOINT` | `http://127.0.0.1:8000` | kumod HTTP listener |
| `KUMO_MCP_TSA_ENDPOINT` | `http://127.0.0.1:8001` | tsa-daemon HTTP listener |
| `KUMO_MCP_USERNAME` / `KUMO_MCP_PASSWORD` | unset | HTTP basic auth (if required by ACLs) |
| `KUMO_MCP_TIMEOUT` | `60` | request timeout (seconds) |
| `KUMO_MCP_READ_ONLY` | unset/false | set to `1` to block write/destructive tools |

The MCP process must be able to reach the HTTP listener (same trust model as `kcli`). Prefer binding admin listeners to localhost or protecting them with ACLs + auth.

## Run standalone

```bash
export KUMO_MCP_ENDPOINT=http://127.0.0.1:8000
kumo-mcp
# or: python -m kumo_mcp
```

Uses **stdio** transport (standard for Claude Desktop, Cursor, etc.).

## LLM client configuration

### Claude Desktop / Claude Code

Add to your MCP config (paths will vary):

```json
{
  "mcpServers": {
    "kumomta": {
      "command": "/absolute/path/to/tools/kumo-mcp/.venv/bin/kumo-mcp",
      "env": {
        "KUMO_MCP_ENDPOINT": "http://127.0.0.1:8000",
        "KUMO_MCP_TSA_ENDPOINT": "http://127.0.0.1:8001"
      }
    }
  }
}
```

### Cursor

Same shape under MCP settings — `command` + `env`.

### Grok / other stdio MCP hosts

Point the host at the `kumo-mcp` executable with the env vars above.

### Read-only mode for safer assistants

```json
"env": {
  "KUMO_MCP_ENDPOINT": "http://127.0.0.1:8000",
  "KUMO_MCP_READ_ONLY": "1"
}
```

## Tool catalog (v1)

### Read / observe

- `describe_connection` — endpoints, read-only flag
- `check_liveness`, `machine_info`, `memory_stats`, `task_dump`
- `get_metrics`, `get_metrics_json`, `delivery_summary`
- `bounce_list`, `suspend_list`, `suspend_ready_q_list`
- `inspect_message`, `inspect_sched_q`, `ready_q_states`
- `tsa_status`, `tsa_machine_info`, `tsa_get_shaping_config`
- `tsa_get_bounced`, `tsa_get_suspended`, `tsa_get_metrics_json`

### Write / destructive (annotated; blocked when `KUMO_MCP_READ_ONLY=1`)

- `inject_email` — send mail
- `bounce`, `bounce_cancel`
- `suspend`, `suspend_cancel`
- `suspend_ready_q`, `suspend_ready_q_cancel`
- `rebind`
- `bump_config_epoch`, `set_diagnostic_log_filter`
- `xfer`, `xfer_cancel`
- `tsa_bump_config_epoch`, `tsa_set_diagnostic_log_filter`

Destructive tools include `destructiveHint` annotations and warn in descriptions. **Admin bounce with no match criteria can bounce all queues.**

## Security & deliverability notes

- Treat this MCP like root access to your MTA admin API.
- Do not expose the MCP process or unauthenticated kumod admin HTTP to the public internet.
- Prefer `KUMO_MCP_READ_ONLY=1` for exploratory LLM sessions.
- `inject_email` can send real traffic — use test recipients / sink environments first.
- Prefer scoped bounce/suspend/rebind (domain/tenant/campaign/queue) over global operations.

## Relationship to `kcli` and OpenAPI

| Surface | Covered |
|---------|---------|
| `kcli` subcommands (bounce, suspend, rebind, inspect, xfer, …) | Yes (HTTP equivalents) |
| `kcli top` / SMTP trace WebSockets | No (v1) |
| `POST /api/inject/v1` | Yes |
| `/metrics`, `/metrics.json` | Yes |
| OpenAPI: `docs/reference/kumod.openapi.json` | Primary contract |
| OpenAPI: `docs/reference/tsa-daemon.openapi.json` | TSA tools |

## Development

```bash
cd tools/kumo-mcp
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## License

Same as the KumoMTA monorepo (see top-level `LICENSE`).
