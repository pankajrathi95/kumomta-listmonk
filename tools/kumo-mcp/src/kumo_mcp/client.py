"""HTTP client for KumoMTA kumod and tsa-daemon APIs."""

from __future__ import annotations

import json
import os
from typing import Any, Optional
from urllib.parse import urljoin

import httpx

DEFAULT_ENDPOINT = "http://127.0.0.1:8000"
DEFAULT_TSA_ENDPOINT = "http://127.0.0.1:8001"
DEFAULT_TIMEOUT = 60.0


class KumoMcpError(Exception):
    """Raised for configuration or HTTP errors."""


class ReadOnlyError(KumoMcpError):
    """Raised when a write tool is invoked while read-only mode is enabled."""


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class KumoClient:
    """Thin async HTTP client targeting a KumoMTA HTTP listener."""

    def __init__(
        self,
        endpoint: Optional[str] = None,
        tsa_endpoint: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        timeout: Optional[float] = None,
        read_only: Optional[bool] = None,
    ) -> None:
        self.endpoint = (endpoint or os.environ.get("KUMO_MCP_ENDPOINT")
                         or os.environ.get("KUMO_KCLI_ENDPOINT")
                         or DEFAULT_ENDPOINT).rstrip("/") + "/"
        self.tsa_endpoint = (tsa_endpoint or os.environ.get("KUMO_MCP_TSA_ENDPOINT")
                             or DEFAULT_TSA_ENDPOINT).rstrip("/") + "/"
        self.username = username if username is not None else os.environ.get("KUMO_MCP_USERNAME")
        self.password = password if password is not None else os.environ.get("KUMO_MCP_PASSWORD")
        self.timeout = timeout if timeout is not None else float(
            os.environ.get("KUMO_MCP_TIMEOUT", DEFAULT_TIMEOUT)
        )
        self.read_only = (
            read_only if read_only is not None else _env_bool("KUMO_MCP_READ_ONLY", False)
        )

    def _auth(self) -> Optional[httpx.BasicAuth]:
        if self.username is not None:
            return httpx.BasicAuth(self.username, self.password or "")
        return None

    def require_write(self, operation: str) -> None:
        if self.read_only:
            raise ReadOnlyError(
                f"Refusing '{operation}': KUMO_MCP_READ_ONLY is enabled. "
                "Unset it or set KUMO_MCP_READ_ONLY=0 to allow write/destructive tools."
            )

    async def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: Optional[dict[str, Any]] = None,
        base: Optional[str] = None,
        expect_json: bool = True,
    ) -> Any:
        url = urljoin(base or self.endpoint, path.lstrip("/"))
        # Drop None params
        clean_params: Optional[dict[str, Any]] = None
        if params:
            clean_params = {k: v for k, v in params.items() if v is not None}

        async with httpx.AsyncClient(
            timeout=self.timeout,
            auth=self._auth(),
            follow_redirects=True,
        ) as client:
            response = await client.request(
                method,
                url,
                json=json_body,
                params=clean_params,
            )

        text = response.text
        if response.status_code >= 400:
            raise KumoMcpError(
                f"{method} {url} -> HTTP {response.status_code}: {text[:4000]}"
            )

        if not expect_json:
            return text

        if not text.strip():
            return {"ok": True, "status_code": response.status_code}

        try:
            return response.json()
        except json.JSONDecodeError:
            return {"ok": True, "status_code": response.status_code, "text": text}

    async def get_text(self, path: str, *, base: Optional[str] = None,
                       params: Optional[dict[str, Any]] = None) -> str:
        return await self.request(
            "GET", path, base=base, params=params, expect_json=False
        )

    # --- kumod convenience ---

    async def metrics_text(self) -> str:
        return await self.get_text("/metrics")

    async def metrics_json(self) -> Any:
        return await self.request("GET", "/metrics.json")

    async def machine_info(self) -> Any:
        return await self.request("GET", "/api/machine-info")

    async def check_liveness(self) -> Any:
        return await self.request("GET", "/api/check-liveness/v1")

    async def memory_stats(self) -> Any:
        return await self.request("GET", "/api/admin/memory/stats")

    async def task_dump(self) -> str:
        return await self.get_text("/api/admin/task-dump")

    async def inject_v1(self, body: dict[str, Any]) -> Any:
        self.require_write("inject_email")
        return await self.request("POST", "/api/inject/v1", json_body=body)

    async def bounce_list(self) -> Any:
        return await self.request("GET", "/api/admin/bounce/v1")

    async def bounce(self, body: dict[str, Any]) -> Any:
        self.require_write("bounce")
        return await self.request("POST", "/api/admin/bounce/v1", json_body=body)

    async def bounce_cancel(self, body: dict[str, Any]) -> Any:
        self.require_write("bounce_cancel")
        return await self.request("DELETE", "/api/admin/bounce/v1", json_body=body)

    async def suspend_list(self) -> Any:
        return await self.request("GET", "/api/admin/suspend/v1")

    async def suspend(self, body: dict[str, Any]) -> Any:
        self.require_write("suspend")
        return await self.request("POST", "/api/admin/suspend/v1", json_body=body)

    async def suspend_cancel(self, body: dict[str, Any]) -> Any:
        self.require_write("suspend_cancel")
        return await self.request("DELETE", "/api/admin/suspend/v1", json_body=body)

    async def suspend_ready_q_list(self) -> Any:
        return await self.request("GET", "/api/admin/suspend-ready-q/v1")

    async def suspend_ready_q(self, body: dict[str, Any]) -> Any:
        self.require_write("suspend_ready_q")
        return await self.request("POST", "/api/admin/suspend-ready-q/v1", json_body=body)

    async def suspend_ready_q_cancel(self, body: dict[str, Any]) -> Any:
        self.require_write("suspend_ready_q_cancel")
        return await self.request(
            "DELETE", "/api/admin/suspend-ready-q/v1", json_body=body
        )

    async def rebind(self, body: dict[str, Any]) -> Any:
        self.require_write("rebind")
        return await self.request("POST", "/api/admin/rebind/v1", json_body=body)

    async def inspect_message(self, message_id: str, want_body: bool = False) -> Any:
        return await self.request(
            "GET",
            "/api/admin/inspect-message/v1",
            params={"id": message_id, "want_body": want_body},
        )

    async def inspect_sched_q(
        self,
        queue_name: str,
        want_body: bool = False,
        limit: Optional[int] = None,
    ) -> Any:
        return await self.request(
            "GET",
            "/api/admin/inspect-sched-q/v1",
            params={
                "queue_name": queue_name,
                "want_body": want_body,
                "limit": limit,
            },
        )

    async def ready_q_states(self, queues: Optional[list[str]] = None) -> Any:
        params: dict[str, Any] = {}
        if queues:
            # httpx encodes list as repeated query keys which axum/serde typically accepts
            params["queues"] = queues
        return await self.request(
            "GET", "/api/admin/ready-q-states/v1", params=params or None
        )

    async def set_diagnostic_log_filter(self, filter: str) -> Any:
        self.require_write("set_diagnostic_log_filter")
        return await self.request(
            "POST",
            "/api/admin/set_diagnostic_log_filter/v1",
            json_body={"filter": filter},
        )

    async def bump_config_epoch(self) -> Any:
        self.require_write("bump_config_epoch")
        return await self.request(
            "POST", "/api/admin/bump-config-epoch", json_body={}, expect_json=False
        )

    async def xfer(self, body: dict[str, Any]) -> Any:
        self.require_write("xfer")
        return await self.request("POST", "/api/admin/xfer/v1", json_body=body)

    async def xfer_cancel(self, body: dict[str, Any]) -> Any:
        self.require_write("xfer_cancel")
        return await self.request("POST", "/api/admin/xfer/cancel/v1", json_body=body)

    # --- TSA ---

    async def tsa_metrics_json(self) -> Any:
        return await self.request("GET", "/metrics.json", base=self.tsa_endpoint)

    async def tsa_metrics_text(self) -> str:
        return await self.get_text("/metrics", base=self.tsa_endpoint)

    async def tsa_machine_info(self) -> Any:
        return await self.request("GET", "/api/machine-info", base=self.tsa_endpoint)

    async def tsa_status(self) -> Any:
        return await self.request("GET", "/tsa/status", base=self.tsa_endpoint)

    async def tsa_get_shaping_toml(self) -> str:
        return await self.get_text("/get_config_v1/shaping.toml", base=self.tsa_endpoint)

    async def tsa_get_bounced(self) -> Any:
        return await self.request(
            "GET", "/get_bounce_v1/bounced.json", base=self.tsa_endpoint
        )

    async def tsa_get_suspended(self) -> Any:
        return await self.request(
            "GET", "/get_suspension_v1/suspended.json", base=self.tsa_endpoint
        )

    async def tsa_bump_config_epoch(self) -> Any:
        self.require_write("tsa_bump_config_epoch")
        return await self.request(
            "POST",
            "/api/admin/bump-config-epoch",
            base=self.tsa_endpoint,
            json_body={},
            expect_json=False,
        )

    async def tsa_set_diagnostic_log_filter(self, filter: str) -> Any:
        self.require_write("tsa_set_diagnostic_log_filter")
        return await self.request(
            "POST",
            "/api/admin/set_diagnostic_log_filter/v1",
            base=self.tsa_endpoint,
            json_body={"filter": filter},
        )


def as_json_text(data: Any, *, max_chars: int = 120_000) -> str:
    """Serialize tool results for MCP text content, with a soft size cap."""
    if isinstance(data, str):
        text = data
    else:
        text = json.dumps(data, indent=2, default=str)
    if len(text) > max_chars:
        return (
            text[:max_chars]
            + f"\n\n... [truncated: {len(text) - max_chars} more chars; "
            "narrow your filter or use a more specific tool]"
        )
    return text
