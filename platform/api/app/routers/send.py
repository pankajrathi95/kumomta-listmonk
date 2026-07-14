from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from typing import Optional
from app.db import get_db
from app.models import ApiKey, Organization, Message
from app.schemas import SendEmailIn
from app.security import get_api_key_auth
from app.services.mail_send import send_email

router = APIRouter(tags=["send"])


@router.post("/emails")
@router.post("/api/emails")
def send(
    body: SendEmailIn,
    auth: tuple[ApiKey, Organization] = Depends(get_api_key_auth),
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
):
    key, org = auth
    if "send" not in (key.scopes or []):
        raise HTTPException(403, "API key missing send scope")
    to = body.to if isinstance(body.to, list) else [body.to]
    try:
        msg = send_email(
            db,
            org,
            from_=body.from_,
            to=to,
            subject=body.subject,
            html=body.html,
            text=body.text,
            reply_to=body.reply_to,
            headers=body.headers,
            stream=body.stream,
            idempotency_key=idempotency_key,
        )
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {
        "id": str(msg.id),
        "from": msg.from_email,
        "to": [msg.to_email],
        "subject": msg.subject,
        "status": msg.status,
        "stream": msg.stream,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
        "error": msg.error or None,
    }


@router.get("/emails/{message_id}")
@router.get("/api/emails/{message_id}")
def get_email(
    message_id: str,
    auth: tuple[ApiKey, Organization] = Depends(get_api_key_auth),
    db: Session = Depends(get_db),
):
    key, org = auth
    msg = db.get(Message, message_id)
    if not msg or msg.org_id != org.id:
        raise HTTPException(404, "Message not found")
    return {
        "id": str(msg.id),
        "from": msg.from_email,
        "to": [msg.to_email],
        "subject": msg.subject,
        "status": msg.status,
        "stream": msg.stream,
        "error": msg.error or None,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
        "updated_at": msg.updated_at.isoformat() if msg.updated_at else None,
    }
