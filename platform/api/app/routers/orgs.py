from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import User, Organization, Membership, Domain, Message, ApiKey, Plan, Subscription
from app.security import get_current_user, require_org_member
from app.config import get_settings

router = APIRouter(prefix="/orgs", tags=["orgs"])
settings = get_settings()


@router.get("/{org_id}")
def get_org(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_member(org_id, user, db)
    org = db.get(Organization, uuid.UUID(str(org_id)))
    if not org:
        raise HTTPException(404, "Not found")
    sub = db.query(Subscription).filter(Subscription.org_id == org.id).first()
    plan = db.get(Plan, sub.plan_id) if sub else None
    domain_count = db.query(Domain).filter(Domain.org_id == org.id).count()
    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "domain_limit": org.domain_limit,
        "monthly_send_limit": org.monthly_send_limit,
        "sends_this_month": org.sends_this_month,
        "domain_count": domain_count,
        "require_verified_domain": org.require_verified_domain,
        "listmonk_url": settings.listmonk_public_url,
        "public_ip": settings.public_ip,
        "helo_hostname": settings.helo_hostname,
        "subscription": {
            "status": sub.status if sub else "none",
            "plan": {
                "id": plan.id,
                "name": plan.name,
                "price_cents": plan.price_cents,
            }
            if plan
            else None,
        },
    }


@router.get("/{org_id}/stats")
def stats(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_member(org_id, user, db)
    oid = uuid.UUID(str(org_id))
    rows = (
        db.query(Message.status, func.count(Message.id))
        .filter(Message.org_id == oid)
        .group_by(Message.status)
        .all()
    )
    by_status = {s: c for s, c in rows}
    return {
        "by_status": by_status,
        "total": sum(by_status.values()),
        "domains": db.query(Domain).filter(Domain.org_id == oid).count(),
        "api_keys": db.query(ApiKey).filter(ApiKey.org_id == oid, ApiKey.revoked_at.is_(None)).count(),
    }
