from __future__ import annotations
import uuid
from email.utils import formataddr, parseaddr
from typing import Any, Optional
import httpx
from sqlalchemy.orm import Session
from app.config import get_settings
from app.models import (
    Organization,
    Domain,
    Message,
    MessageEvent,
    Suppression,
)

settings = get_settings()


def parse_from(raw: str) -> tuple[Optional[str], str]:
    name, addr = parseaddr(raw)
    if not addr or "@" not in addr:
        raise ValueError(f"Invalid from: {raw}")
    return name or None, addr.lower()


def domain_of(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


def send_email(
    db: Session,
    org: Organization,
    *,
    from_: str,
    to: list[str],
    subject: str,
    html: Optional[str] = None,
    text: Optional[str] = None,
    reply_to: Optional[str] = None,
    headers: Optional[dict] = None,
    stream: Optional[str] = None,
    idempotency_key: Optional[str] = None,
) -> Message:
    display, from_email = parse_from(from_)
    dname = domain_of(from_email)
    domain = (
        db.query(Domain)
        .filter(Domain.org_id == org.id, Domain.name == dname)
        .first()
    )
    if not domain:
        raise PermissionError(f"Domain '{dname}' is not registered for this organization")
    if org.require_verified_domain and domain.status != "verified":
        raise PermissionError(f"Domain '{dname}' is not verified yet (status={domain.status})")

    # stream isolation: domain owns the stream
    st = domain.stream
    if stream and stream != domain.stream:
        raise PermissionError(
            f"Domain '{dname}' is configured for {domain.stream} mail only"
        )

    if org.sends_this_month >= org.monthly_send_limit:
        raise PermissionError("Monthly send limit reached for this plan")

    recipients = to if isinstance(to, list) else [to]
    if not recipients:
        raise ValueError("At least one recipient required")

    # suppression
    for r in recipients:
        sup = (
            db.query(Suppression)
            .filter(Suppression.org_id == org.id, Suppression.email == r.lower())
            .first()
        )
        if sup:
            msg = Message(
                org_id=org.id,
                domain_id=domain.id,
                stream=st,
                status="suppressed",
                from_email=from_email,
                to_email=r.lower(),
                subject=subject,
                error=f"suppressed:{sup.reason}",
            )
            db.add(msg)
            db.commit()
            db.refresh(msg)
            return msg

    to_email = recipients[0].lower()
    message_id = uuid.uuid4()
    hdrs = {
        "From": formataddr((display, from_email)) if display else from_email,
        "Subject": subject,
        "Message-ID": f"<{message_id}@{dname}>",
        "X-Tenant": str(org.id),
        "X-Campaign": st,
        "X-Stream": st,
    }
    if reply_to:
        hdrs["Reply-To"] = reply_to
    if headers:
        for k, v in headers.items():
            if k.lower() not in ("from", "message-id"):
                hdrs[k] = v

    content: dict[str, Any] = {"headers": hdrs, "text_body": text, "html_body": html}
    payload = {
        "envelope_sender": f"{settings.default_envelope_local}@{dname}",
        "content": content,
        "recipients": [{"email": e} for e in recipients],
    }

    msg = Message(
        id=message_id,
        org_id=org.id,
        domain_id=domain.id,
        stream=st,
        status="queued",
        from_email=from_email,
        to_email=to_email,
        subject=subject,
        meta={"idempotency_key": idempotency_key, "recipient_count": len(recipients)},
    )
    db.add(msg)
    db.add(MessageEvent(message_id=message_id, org_id=org.id, type="queued", detail={}))
    db.commit()

    try:
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(settings.kumo_inject_url, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"Kumo inject {resp.status_code}: {resp.text[:500]}")
            result = resp.json()
        fail = int(result.get("fail_count") or 0)
        success = int(result.get("success_count") or 0)
        if fail and not success:
            msg.status = "failed"
            msg.error = "; ".join(map(str, result.get("errors") or ["inject failed"]))
        else:
            msg.status = "sent"
            org.sends_this_month += len(recipients)
        db.add(MessageEvent(message_id=message_id, org_id=org.id, type=msg.status, detail=result))
        db.commit()
        db.refresh(msg)
        # enqueue webhook via redis list
        try:
            import redis, json
            r = redis.from_url(settings.redis_url)
            r.lpush(
                "webhook_jobs",
                json.dumps(
                    {
                        "org_id": str(org.id),
                        "event": f"email.{msg.status}",
                        "data": {
                            "id": str(msg.id),
                            "from": msg.from_email,
                            "to": [msg.to_email],
                            "subject": msg.subject,
                            "status": msg.status,
                            "stream": msg.stream,
                        },
                    }
                ),
            )
        except Exception:
            pass
        return msg
    except Exception as e:
        msg.status = "failed"
        msg.error = str(e)
        db.add(MessageEvent(message_id=message_id, org_id=org.id, type="failed", detail={"error": str(e)}))
        db.commit()
        db.refresh(msg)
        return msg
