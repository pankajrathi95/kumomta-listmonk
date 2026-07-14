from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from email.utils import formataddr, parseaddr
from typing import Any

import httpx

from .config import Settings
from .domains_store import is_domain_allowed
from .models import SendEmailRequest


FROM_RE = re.compile(r"^(.+@.+)$")


def parse_from(raw: str) -> tuple[str | None, str]:
    name, addr = parseaddr(raw)
    if not addr or "@" not in addr:
        raise ValueError(f"Invalid from address: {raw}")
    return (name or None, addr.lower())


def domain_of(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


def ensure_allowed_domain(from_email: str, settings: Settings) -> None:
    d = domain_of(from_email)
    if not is_domain_allowed(d, settings):
        raise PermissionError(
            f"Domain '{d}' is not allowed. Add it in the Domains UI at /manage"
        )


def build_kumo_payload(req: SendEmailRequest, settings: Settings, message_id: str) -> dict[str, Any]:
    display_name, from_email = parse_from(req.from_)
    ensure_allowed_domain(from_email, settings)

    to_list = req.to if isinstance(req.to, list) else [req.to]
    if not to_list:
        raise ValueError("At least one recipient is required")

    headers: dict[str, str] = {
        "From": formataddr((display_name, from_email)) if display_name else from_email,
        "Subject": req.subject,
        "Message-ID": f"<{message_id}@{domain_of(from_email)}>",
        "X-Campaign": "api",
        "X-Tenant": "default",
    }
    if req.headers:
        # Do not allow overriding critical auth headers casually
        for k, v in req.headers.items():
            if k.lower() in {"from", "message-id"}:
                continue
            headers[k] = v

    if req.reply_to:
        headers["Reply-To"] = ", ".join(req.reply_to if isinstance(req.reply_to, list) else [req.reply_to])
    if req.cc:
        headers["Cc"] = ", ".join(req.cc if isinstance(req.cc, list) else [req.cc])

    content: dict[str, Any] = {
        "headers": headers,
        "text_body": req.text,
        "html_body": req.html,
    }

    if req.attachments:
        content["attachments"] = [
            {
                "file_name": a.filename,
                "data": a.content,  # already base64
                "content_type": a.content_type or "application/octet-stream",
                "content_transfer_encoding": "base64",
            }
            for a in req.attachments
        ]

    # Recipients: primary To + Bcc (Bcc not in headers)
    recipients = [{"email": e} for e in to_list]
    if req.bcc:
        for e in req.bcc if isinstance(req.bcc, list) else [req.bcc]:
            recipients.append({"email": e})
    if req.cc:
        for e in req.cc if isinstance(req.cc, list) else [req.cc]:
            if not any(r["email"] == e for r in recipients):
                recipients.append({"email": e})

    envelope_domain = domain_of(from_email)
    envelope_sender = f"{settings.default_envelope_local}@{envelope_domain}"

    return {
        "envelope_sender": envelope_sender,
        "content": content,
        "recipients": recipients,
    }


async def inject_via_kumo(payload: dict[str, Any], settings: Settings) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(settings.kumo_inject_url, json=payload)
        if resp.status_code >= 400:
            detail = resp.text
            raise RuntimeError(f"Kumo inject failed ({resp.status_code}): {detail}")
        return resp.json()


def new_message_id() -> str:
    return str(uuid.uuid4())


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
