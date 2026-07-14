from __future__ import annotations
import uuid
import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import User, ApiKey, WebhookEndpoint, Suppression, Message, MessageEvent
from app.schemas import ApiKeyCreate, WebhookCreate, SuppressionCreate
from app.security import get_current_user, require_org_member, generate_api_key

router = APIRouter(tags=["keys-webhooks"])


@router.get("/orgs/{org_id}/api-keys")
def list_keys(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_member(org_id, user, db)
    keys = db.query(ApiKey).filter(ApiKey.org_id == uuid.UUID(str(org_id))).order_by(ApiKey.created_at.desc()).all()
    return {
        "data": [
            {
                "id": str(k.id),
                "name": k.name,
                "prefix": k.prefix,
                "scopes": k.scopes,
                "revoked": k.revoked_at is not None,
                "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
                "created_at": k.created_at.isoformat() if k.created_at else None,
            }
            for k in keys
        ]
    }


@router.post("/orgs/{org_id}/api-keys", status_code=201)
def create_key(
    org_id: str, body: ApiKeyCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db, roles=["owner", "admin"])
    raw, prefix, kh = generate_api_key()
    k = ApiKey(org_id=org_id, name=body.name, prefix=prefix, key_hash=kh, scopes=body.scopes)
    db.add(k)
    db.commit()
    db.refresh(k)
    return {
        "id": str(k.id),
        "name": k.name,
        "prefix": k.prefix,
        "key": raw,
        "scopes": k.scopes,
        "note": "Copy this key now. It will not be shown again.",
    }


@router.delete("/orgs/{org_id}/api-keys/{key_id}")
def revoke_key(
    org_id: str, key_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db, roles=["owner", "admin"])
    k = db.get(ApiKey, key_id)
    if not k or str(k.org_id) != org_id:
        raise HTTPException(404, "Not found")
    k.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return {"revoked": True}


@router.get("/orgs/{org_id}/webhooks")
def list_webhooks(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_member(org_id, user, db)
    rows = db.query(WebhookEndpoint).filter(WebhookEndpoint.org_id == uuid.UUID(str(org_id))).all()
    return {
        "data": [
            {
                "id": str(w.id),
                "url": w.url,
                "events": w.events,
                "enabled": w.enabled,
                "secret": w.secret,
                "created_at": w.created_at.isoformat() if w.created_at else None,
            }
            for w in rows
        ]
    }


@router.post("/orgs/{org_id}/webhooks", status_code=201)
def create_webhook(
    org_id: str, body: WebhookCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db, roles=["owner", "admin"])
    w = WebhookEndpoint(
        org_id=org_id, url=body.url, events=body.events, secret=secrets.token_hex(16)
    )
    db.add(w)
    db.commit()
    db.refresh(w)
    return {"id": str(w.id), "url": w.url, "secret": w.secret, "events": w.events}


@router.delete("/orgs/{org_id}/webhooks/{wid}")
def delete_webhook(
    org_id: str, wid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db, roles=["owner", "admin"])
    w = db.get(WebhookEndpoint, wid)
    if not w or str(w.org_id) != org_id:
        raise HTTPException(404)
    db.delete(w)
    db.commit()
    return {"deleted": True}


@router.get("/orgs/{org_id}/messages")
def list_messages(
    org_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    limit: int = 50,
    offset: int = 0,
):
    require_org_member(org_id, user, db)
    q = (
        db.query(Message)
        .filter(Message.org_id == uuid.UUID(str(org_id)))
        .order_by(Message.created_at.desc())
        .offset(offset)
        .limit(min(limit, 200))
    )
    rows = q.all()
    return {
        "data": [
            {
                "id": str(m.id),
                "from": m.from_email,
                "to": m.to_email,
                "subject": m.subject,
                "status": m.status,
                "stream": m.stream,
                "error": m.error or None,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in rows
        ]
    }


@router.get("/orgs/{org_id}/messages/{mid}")
def message_detail(
    org_id: str, mid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db)
    m = db.get(Message, mid)
    if not m or str(m.org_id) != org_id:
        raise HTTPException(404)
    events = (
        db.query(MessageEvent)
        .filter(MessageEvent.message_id == m.id)
        .order_by(MessageEvent.created_at.asc())
        .all()
    )
    return {
        "id": str(m.id),
        "from": m.from_email,
        "to": m.to_email,
        "subject": m.subject,
        "status": m.status,
        "stream": m.stream,
        "error": m.error or None,
        "meta": m.meta,
        "events": [
            {"type": e.type, "detail": e.detail, "at": e.created_at.isoformat() if e.created_at else None}
            for e in events
        ],
    }


@router.get("/orgs/{org_id}/suppressions")
def list_suppressions(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_member(org_id, user, db)
    rows = db.query(Suppression).filter(Suppression.org_id == uuid.UUID(str(org_id))).order_by(Suppression.created_at.desc()).limit(500).all()
    return {
        "data": [
            {
                "id": str(s.id),
                "email": s.email,
                "reason": s.reason,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in rows
        ]
    }


@router.post("/orgs/{org_id}/suppressions", status_code=201)
def add_suppression(
    org_id: str, body: SuppressionCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db, roles=["owner", "admin", "member"])
    email = body.email.lower()
    existing = db.query(Suppression).filter(Suppression.org_id == uuid.UUID(str(org_id)), Suppression.email == email).first()
    if existing:
        return {"id": str(existing.id), "email": email, "reason": existing.reason}
    s = Suppression(org_id=org_id, email=email, reason=body.reason)
    db.add(s)
    db.commit()
    db.refresh(s)
    return {"id": str(s.id), "email": s.email, "reason": s.reason}


@router.delete("/orgs/{org_id}/suppressions/{sid}")
def del_suppression(
    org_id: str, sid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db, roles=["owner", "admin"])
    s = db.get(Suppression, sid)
    if not s or str(s.org_id) != org_id:
        raise HTTPException(404)
    db.delete(s)
    db.commit()
    return {"deleted": True}
