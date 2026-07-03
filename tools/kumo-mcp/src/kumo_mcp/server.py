"""KumoMTA MCP server — tools for metrics, inject, and admin HTTP APIs.

Environment:
  KUMO_MCP_ENDPOINT / KUMO_KCLI_ENDPOINT  kumod HTTP base (default http://127.0.0.1:8000)
  KUMO_MCP_TSA_ENDPOINT                   tsa-daemon HTTP base (default http://127.0.0.1:8001)
  KUMO_MCP_USERNAME / KUMO_MCP_PASSWORD   optional HTTP basic auth
  KUMO_MCP_TIMEOUT                        request timeout seconds (default 60)
  KUMO_MCP_READ_ONLY                      if 1/true, block write/destructive tools
"""

from __future__ import annotations

from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

from kumo_mcp.client import KumoClient, KumoMcpError, as_json_text
from kumo_mcp.metrics_util import (
    filter_metrics_json,
    filter_metrics_text,
    summarize_delivery_counters,
)

mcp = FastMCP(
    "kumoMTA",
    instructions=(
        "You are connected to a KumoMTA mail transfer agent via its HTTP API. "
        "Use read tools first (metrics, liveness, machine_info, list bounces/suspends, inspect) "
        "before destructive actions. "
        "Administrative bounce/suspend/rebind/xfer can affect large volumes of mail; "
        "always set a specific domain/tenant/campaign/queue when possible. "
        "Config in KumoMTA is primarily Lua policy on disk; this MCP exposes runtime admin "
        "APIs and metrics only (not full policy file editing). "
        "Use bump_config_epoch after external policy changes to force reload."
    ),
)

_client: Optional[KumoClient] = None


def get_client() -> KumoClient:
    global _client
    if _client is None:
        _client = KumoClient()
    return _client


def _ok(data: Any) -> str:
    return as_json_text(data)


def _err(exc: BaseException) -> str:
    return f"ERROR: {type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# Health / identity
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "Check KumoMTA liveness",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def check_liveness() -> str:
    """Check whether kumod is alive and accepting work (GET /api/check-liveness/v1)."""
    try:
        return _ok(await get_client().check_liveness())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Get machine info",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def machine_info() -> str:
    """Return host/machine identity info for the kumod instance (GET /api/machine-info)."""
    try:
        return _ok(await get_client().machine_info())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Get memory stats",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def memory_stats() -> str:
    """Return kumod memory statistics (GET /api/admin/memory/stats)."""
    try:
        return _ok(await get_client().memory_stats())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Get task dump",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def task_dump() -> str:
    """Return a debug task dump from kumod (GET /api/admin/task-dump). Large output."""
    try:
        return _ok(await get_client().task_dump())
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "Get Prometheus metrics (text)",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def get_metrics(
    name_prefix: Optional[str] = None,
    name_regex: Optional[str] = None,
    names: Optional[list[str]] = None,
    max_lines: int = 2000,
) -> str:
    """Fetch kumod Prometheus metrics (GET /metrics).

    Prefer filtering: full scrapes on busy nodes are huge.
    Args:
        name_prefix: only metrics whose name starts with this prefix
        name_regex: only metrics matching this regex
        names: exact metric family names to include
        max_lines: truncate output after this many lines
    """
    try:
        text = await get_client().metrics_text()
        return filter_metrics_text(
            text,
            name_prefix=name_prefix,
            name_regex=name_regex,
            names=names,
            max_lines=max_lines,
        )
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Get metrics as JSON",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def get_metrics_json(
    name_prefix: Optional[str] = None,
    name_regex: Optional[str] = None,
    names: Optional[list[str]] = None,
) -> str:
    """Fetch kumod metrics as JSON (GET /metrics.json). Prefer filters on busy nodes.

    Args:
        name_prefix: only keys starting with this prefix
        name_regex: only keys matching this regex
        names: exact top-level metric names
    """
    try:
        data = await get_client().metrics_json()
        filtered = filter_metrics_json(
            data, name_prefix=name_prefix, name_regex=name_regex, names=names
        )
        return _ok(filtered)
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Delivery metrics summary",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def delivery_summary() -> str:
    """High-signal delivery/queue/memory counters from metrics.json (LLM-friendly summary)."""
    try:
        data = await get_client().metrics_json()
        if not isinstance(data, dict):
            return _ok(data)
        return _ok(summarize_delivery_counters(data))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Inject (send mail)
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "Inject / send email (DANGEROUS)",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def inject_email(
    envelope_sender: str,
    content: Any,
    recipients: list[dict[str, Any]],
    substitutions: Optional[dict[str, Any]] = None,
    deferred_generation: Optional[bool] = None,
    deferred_spool: Optional[bool] = None,
    meta: Optional[dict[str, Any]] = None,
    template_dialect: Optional[str] = None,
) -> str:
    """Inject one or more messages via HTTP (POST /api/inject/v1). DESTRUCTIVE: sends real mail.

    Args:
        envelope_sender: MAIL FROM / envelope sender address
        content: RFC822 string body, or a Content object (text_body/html_body/headers/etc.)
        recipients: list of objects with at least {"email": "..."}; optional name, substitutions
        substitutions: global template substitutions
        deferred_generation: queue generation asynchronously when true
        deferred_spool: deferred spool mode when supported
        meta: message metadata map
        template_dialect: e.g. MiniJinja (default), Jinja, Handlebars, Static
    """
    try:
        body: dict[str, Any] = {
            "envelope_sender": envelope_sender,
            "content": content,
            "recipients": recipients,
        }
        if substitutions is not None:
            body["substitutions"] = substitutions
        if deferred_generation is not None:
            body["deferred_generation"] = deferred_generation
        if deferred_spool is not None:
            body["deferred_spool"] = deferred_spool
        if meta is not None:
            body["meta"] = meta
        if template_dialect is not None:
            body["template_dialect"] = template_dialect
        return _ok(await get_client().inject_v1(body))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Bounce (admin)
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "List admin bounces",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def bounce_list() -> str:
    """List active administrative bounce directives (GET /api/admin/bounce/v1)."""
    try:
        return _ok(await get_client().bounce_list())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Create admin bounce (DANGEROUS)",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def bounce(
    reason: str,
    domain: Optional[str] = None,
    campaign: Optional[str] = None,
    tenant: Optional[str] = None,
    routing_domain: Optional[str] = None,
    queue_names: Optional[list[str]] = None,
    duration: Optional[str] = None,
    expires: Optional[str] = None,
    suppress_logging: Optional[bool] = None,
) -> str:
    """Administratively bounce matching queued messages (POST /api/admin/bounce/v1).

    DANGEROUS and irreversible for matched messages. If you omit all of domain,
    campaign, tenant, routing_domain, and queue_names, ALL queues match.

    Args:
        reason: required operator reason (logged)
        domain / campaign / tenant / routing_domain: match criteria
        queue_names: exact scheduled queue names (takes precedence if set)
        duration: how long the directive stays active (e.g. "5m", "1h"); default server-side ~5m
        expires: optional absolute expiry timestamp instead of duration
        suppress_logging: optional
    """
    try:
        body: dict[str, Any] = {"reason": reason}
        for key, val in {
            "domain": domain,
            "campaign": campaign,
            "tenant": tenant,
            "routing_domain": routing_domain,
            "queue_names": queue_names,
            "duration": duration,
            "expires": expires,
            "suppress_logging": suppress_logging,
        }.items():
            if val is not None:
                body[key] = val
        return _ok(await get_client().bounce(body))
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Cancel admin bounce",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def bounce_cancel(id: str) -> str:
    """Cancel an administrative bounce by id (DELETE /api/admin/bounce/v1).

    Args:
        id: bounce entry id from bounce_list
    """
    try:
        return _ok(await get_client().bounce_cancel({"id": id}))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Suspend scheduled queues
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "List scheduled-queue suspends",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def suspend_list() -> str:
    """List active scheduled-queue suspensions (GET /api/admin/suspend/v1)."""
    try:
        return _ok(await get_client().suspend_list())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Suspend scheduled queue (DANGEROUS)",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def suspend(
    reason: str,
    domain: Optional[str] = None,
    campaign: Optional[str] = None,
    tenant: Optional[str] = None,
    queue_names: Optional[list[str]] = None,
    duration: Optional[str] = None,
    expires: Optional[str] = None,
) -> str:
    """Suspend matching scheduled queues (POST /api/admin/suspend/v1).

    Stops delivery for matching mail while active. Scope carefully.

    Args:
        reason: required operator reason
        domain / campaign / tenant: match criteria
        queue_names: exact scheduled queue names if set
        duration / expires: how long the suspend remains active
    """
    try:
        body: dict[str, Any] = {"reason": reason}
        for key, val in {
            "domain": domain,
            "campaign": campaign,
            "tenant": tenant,
            "queue_names": queue_names,
            "duration": duration,
            "expires": expires,
        }.items():
            if val is not None:
                body[key] = val
        return _ok(await get_client().suspend(body))
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Cancel scheduled-queue suspend",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def suspend_cancel(id: str) -> str:
    """Cancel a scheduled-queue suspension by id (DELETE /api/admin/suspend/v1)."""
    try:
        return _ok(await get_client().suspend_cancel({"id": id}))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Suspend ready queues
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "List ready-queue suspends",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def suspend_ready_q_list() -> str:
    """List active ready-queue suspensions (GET /api/admin/suspend-ready-q/v1)."""
    try:
        return _ok(await get_client().suspend_ready_q_list())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Suspend ready queue (DANGEROUS)",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def suspend_ready_q(
    name: str,
    reason: str,
    duration: Optional[str] = None,
    expires: Optional[str] = None,
) -> str:
    """Suspend a ready queue by name (POST /api/admin/suspend-ready-q/v1).

    Args:
        name: ready queue name
        reason: operator reason
        duration / expires: how long the suspend remains active
    """
    try:
        body: dict[str, Any] = {"name": name, "reason": reason}
        if duration is not None:
            body["duration"] = duration
        if expires is not None:
            body["expires"] = expires
        return _ok(await get_client().suspend_ready_q(body))
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Cancel ready-queue suspend",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def suspend_ready_q_cancel(id: str) -> str:
    """Cancel a ready-queue suspension by id (DELETE /api/admin/suspend-ready-q/v1)."""
    try:
        return _ok(await get_client().suspend_ready_q_cancel({"id": id}))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Rebind / inspect / ready-q states
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "Rebind messages (DANGEROUS)",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def rebind(
    reason: str,
    data: dict[str, str],
    domain: Optional[str] = None,
    campaign: Optional[str] = None,
    tenant: Optional[str] = None,
    routing_domain: Optional[str] = None,
    queue_names: Optional[list[str]] = None,
    always_flush: Optional[bool] = None,
    suppress_logging: Optional[bool] = None,
) -> str:
    """Rebind matching messages (POST /api/admin/rebind/v1). Changes routing metadata.

    Args:
        reason: logged reason
        data: string-keyed metadata map passed to rebind policy
        domain / campaign / tenant / routing_domain / queue_names: match criteria
        always_flush: if true, all matched messages become immediately eligible
        suppress_logging: optional
    """
    try:
        body: dict[str, Any] = {"reason": reason, "data": data}
        for key, val in {
            "domain": domain,
            "campaign": campaign,
            "tenant": tenant,
            "routing_domain": routing_domain,
            "queue_names": queue_names,
            "always_flush": always_flush,
            "suppress_logging": suppress_logging,
        }.items():
            if val is not None:
                body[key] = val
        return _ok(await get_client().rebind(body))
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Inspect message by spool id",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def inspect_message(id: str, want_body: bool = False) -> str:
    """Inspect a message by spool id (GET /api/admin/inspect-message/v1).

    Args:
        id: spool message id
        want_body: include message body when true
    """
    try:
        return _ok(await get_client().inspect_message(id, want_body=want_body))
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Inspect scheduled queue",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def inspect_sched_q(
    queue_name: str,
    want_body: bool = False,
    limit: Optional[int] = 20,
) -> str:
    """Sample messages in a scheduled queue (GET /api/admin/inspect-sched-q/v1).

    Args:
        queue_name: scheduled queue name
        want_body: include bodies when true
        limit: max messages to sample (default 20; omit carefully on large queues)
    """
    try:
        return _ok(
            await get_client().inspect_sched_q(
                queue_name, want_body=want_body, limit=limit
            )
        )
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Ready queue states",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def ready_q_states(queues: Optional[list[str]] = None) -> str:
    """Get ready-queue state info (GET /api/admin/ready-q-states/v1).

    Args:
        queues: optional list of ready queue names; all if omitted
    """
    try:
        return _ok(await get_client().ready_q_states(queues))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Runtime config / diagnostics
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "Bump config epoch (reload trigger)",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def bump_config_epoch() -> str:
    """Bump kumod config epoch (POST /api/admin/bump-config-epoch).

    Forces policy/config consumers to re-evaluate after external file changes.
    This is the runtime 'reload' lever; it does not edit policy files.
    """
    try:
        return _ok(await get_client().bump_config_epoch())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Set diagnostic log filter",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def set_diagnostic_log_filter(filter: str) -> str:
    """Set runtime diagnostic log filter (POST /api/admin/set_diagnostic_log_filter/v1).

    Args:
        filter: tracing-style filter, e.g. "kumod=debug" or "info"
    """
    try:
        return _ok(await get_client().set_diagnostic_log_filter(filter))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Xfer
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "Transfer queues to another node (DANGEROUS)",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def xfer(
    reason: str,
    target: Optional[str] = None,
    domain: Optional[str] = None,
    campaign: Optional[str] = None,
    tenant: Optional[str] = None,
    routing_domain: Optional[str] = None,
    queue_names: Optional[list[str]] = None,
    extra: Optional[dict[str, Any]] = None,
) -> str:
    """Initiate message transfer (POST /api/admin/xfer/v1). Cluster ops; use carefully.

    Args:
        reason: logged reason
        target: target node / protocol fields as required by your deployment
        domain / campaign / tenant / routing_domain / queue_names: match criteria
        extra: additional fields merged into the JSON body (for XferProtocol fields)
    """
    try:
        body: dict[str, Any] = {"reason": reason}
        if target is not None:
            body["target"] = target
        for key, val in {
            "domain": domain,
            "campaign": campaign,
            "tenant": tenant,
            "routing_domain": routing_domain,
            "queue_names": queue_names,
        }.items():
            if val is not None:
                body[key] = val
        if extra:
            body.update(extra)
        return _ok(await get_client().xfer(body))
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "Cancel xfer (DANGEROUS)",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def xfer_cancel(
    reason: str,
    domain: Optional[str] = None,
    campaign: Optional[str] = None,
    tenant: Optional[str] = None,
    routing_domain: Optional[str] = None,
    queue_names: Optional[list[str]] = None,
    extra: Optional[dict[str, Any]] = None,
) -> str:
    """Cancel an in-progress xfer (POST /api/admin/xfer/cancel/v1)."""
    try:
        body: dict[str, Any] = {"reason": reason}
        for key, val in {
            "domain": domain,
            "campaign": campaign,
            "tenant": tenant,
            "routing_domain": routing_domain,
            "queue_names": queue_names,
        }.items():
            if val is not None:
                body[key] = val
        if extra:
            body.update(extra)
        return _ok(await get_client().xfer_cancel(body))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# TSA daemon tools
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "TSA status",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def tsa_status() -> str:
    """Get tsa-daemon status (GET /tsa/status). Requires KUMO_MCP_TSA_ENDPOINT."""
    try:
        return _ok(await get_client().tsa_status())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "TSA machine info",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def tsa_machine_info() -> str:
    """Get tsa-daemon machine info (GET /api/machine-info on TSA endpoint)."""
    try:
        return _ok(await get_client().tsa_machine_info())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "TSA shaping.toml config",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def tsa_get_shaping_config() -> str:
    """Fetch the shaping config published by TSA (GET /get_config_v1/shaping.toml)."""
    try:
        return await get_client().tsa_get_shaping_toml()
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "TSA bounced destinations",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def tsa_get_bounced() -> str:
    """Fetch TSA bounce automation state (GET /get_bounce_v1/bounced.json)."""
    try:
        return _ok(await get_client().tsa_get_bounced())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "TSA suspended destinations",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def tsa_get_suspended() -> str:
    """Fetch TSA suspension automation state (GET /get_suspension_v1/suspended.json)."""
    try:
        return _ok(await get_client().tsa_get_suspended())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "TSA metrics JSON",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def tsa_get_metrics_json(
    name_prefix: Optional[str] = None,
    name_regex: Optional[str] = None,
    names: Optional[list[str]] = None,
) -> str:
    """Fetch tsa-daemon metrics.json with optional filters."""
    try:
        data = await get_client().tsa_metrics_json()
        return _ok(
            filter_metrics_json(
                data, name_prefix=name_prefix, name_regex=name_regex, names=names
            )
        )
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "TSA bump config epoch",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
)
async def tsa_bump_config_epoch() -> str:
    """Bump tsa-daemon config epoch (POST /api/admin/bump-config-epoch on TSA)."""
    try:
        return _ok(await get_client().tsa_bump_config_epoch())
    except Exception as e:
        return _err(e)


@mcp.tool(
    annotations={
        "title": "TSA set diagnostic log filter",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": True,
    }
)
async def tsa_set_diagnostic_log_filter(filter: str) -> str:
    """Set tsa-daemon diagnostic log filter."""
    try:
        return _ok(await get_client().tsa_set_diagnostic_log_filter(filter))
    except Exception as e:
        return _err(e)


# ---------------------------------------------------------------------------
# Meta
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations={
        "title": "Describe MCP connection / capabilities",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
)
async def describe_connection() -> str:
    """Show configured endpoints and whether read-only mode is active (no network call)."""
    c = get_client()
    return _ok(
        {
            "kumod_endpoint": c.endpoint,
            "tsa_endpoint": c.tsa_endpoint,
            "read_only": c.read_only,
            "auth_configured": c.username is not None,
            "timeout_seconds": c.timeout,
            "notes": [
                "This MCP maps to kumod/tsa HTTP APIs (same surface as kcli + inject/metrics).",
                "Lua policy files on disk are NOT editable via HTTP; use bump_config_epoch after external edits.",
                "WebSocket tools (trace-smtp-client/server, kcli top) are not exposed in v1.",
                "Set KUMO_MCP_READ_ONLY=1 to block inject/bounce/suspend/rebind/xfer/config writes.",
            ],
        }
    )


def main() -> None:
    # stdio transport is the default for local LLM clients (Claude Desktop, Cursor, etc.)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
