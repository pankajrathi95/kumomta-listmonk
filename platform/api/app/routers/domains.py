from __future__ import annotations
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import User, Domain, Organization, AuditLog
from app.schemas import DomainCreate
from app.security import get_current_user, require_org_member
from app.services.dkim_service import generate_dkim, sync_kumo_policy
from app.services.dns_verify import verify_domain_dns
from app.config import get_settings
import re

router = APIRouter(tags=["domains"])
settings = get_settings()
DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")


def dns_records(domain: Domain) -> list[dict]:
    ip = settings.public_ip or "YOUR_PUBLIC_IP"
    helo = settings.helo_hostname
    return [
        {"record": "SPF", "type": "TXT", "name": domain.name, "value": f"v=spf1 ip4:{ip} -all", "ok": domain.spf_ok},
        {
            "record": "DKIM",
            "type": "TXT",
            "name": f"{domain.selector}._domainkey.{domain.name}",
            "value": f"v=DKIM1; k=rsa; p={domain.dkim_public}",
            "ok": domain.dkim_ok,
        },
        {
            "record": "DMARC",
            "type": "TXT",
            "name": f"_dmarc.{domain.name}",
            "value": f"v=DMARC1; p=quarantine; rua=mailto:dmarc@{domain.name}; pct=100",
            "ok": domain.dmarc_ok,
        },
        {
            "record": "PTR (shared)",
            "type": "PTR",
            "name": helo,
            "value": f"{ip} — one reverse DNS for all domains on this box",
            "ok": None,
        },
    ]


def serialize(d: Domain) -> dict:
    return {
        "id": str(d.id),
        "name": d.name,
        "stream": d.stream,
        "status": d.status,
        "selector": d.selector,
        "spf_ok": d.spf_ok,
        "dkim_ok": d.dkim_ok,
        "dmarc_ok": d.dmarc_ok,
        "dkim_public": d.dkim_public,
        "records": dns_records(d),
        "last_checked_at": d.last_checked_at.isoformat() if d.last_checked_at else None,
        "check_detail": d.check_detail or {},
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


def resync_policy(db: Session) -> None:
    domains = db.query(Domain).all()
    sync_kumo_policy([{"name": d.name} for d in domains])


@router.get("/orgs/{org_id}/domains")
def list_domains(org_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_member(org_id, user, db)
    rows = db.query(Domain).filter(Domain.org_id == uuid.UUID(str(org_id))).order_by(Domain.created_at.desc()).all()
    return {"data": [serialize(d) for d in rows], "public_ip": settings.public_ip, "helo_hostname": settings.helo_hostname}


@router.post("/orgs/{org_id}/domains", status_code=201)
def create_domain(
    org_id: str, body: DomainCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db, roles=["owner", "admin", "member"])
    org = db.get(Organization, uuid.UUID(str(org_id)))
    name = body.name.strip().lower().rstrip(".")
    if not DOMAIN_RE.match(name):
        raise HTTPException(422, "Invalid domain name")
    if db.query(Domain).filter(Domain.org_id == uuid.UUID(str(org_id)), Domain.name == name).first():
        raise HTTPException(400, "Domain already exists in this org")
    count = db.query(Domain).filter(Domain.org_id == uuid.UUID(str(org_id))).count()
    if count >= org.domain_limit:
        raise HTTPException(400, f"Domain limit reached ({org.domain_limit}). Upgrade plan.")
    if body.stream not in ("transactional", "marketing"):
        raise HTTPException(422, "stream must be transactional or marketing")
    stream = body.stream
    pub, selector = generate_dkim(name)
    d = Domain(
        org_id=uuid.UUID(str(org_id)),
        name=name,
        stream=stream,
        status="pending",
        selector=selector,
        dkim_public=pub,
    )
    db.add(d)
    db.add(AuditLog(org_id=uuid.UUID(str(org_id)), user_id=user.id, action="domain.create", detail={"name": name, "stream": stream}))
    db.commit()
    db.refresh(d)
    resync_policy(db)
    return serialize(d)


@router.post("/orgs/{org_id}/domains/{domain_id}/verify")
def verify_domain(
    org_id: str, domain_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db)
    d = db.get(Domain, domain_id)
    if not d or str(d.org_id) != org_id:
        raise HTTPException(404, "Domain not found")
    d.status = "verifying"
    db.commit()
    result = verify_domain_dns(
        d.name, public_ip=settings.public_ip, selector=d.selector, dkim_public=d.dkim_public
    )
    d.spf_ok = result["spf_ok"]
    d.dkim_ok = result["dkim_ok"]
    d.dmarc_ok = result["dmarc_ok"]
    d.check_detail = result["detail"]
    d.last_checked_at = datetime.now(timezone.utc)
    d.status = "verified" if result["verified"] else "failed"
    if d.spf_ok and d.dkim_ok and not d.dmarc_ok:
        # allow partial: SPF+DKIM is usable; DMARC recommended
        d.status = "verified"
    db.commit()
    db.refresh(d)
    return serialize(d)


@router.delete("/orgs/{org_id}/domains/{domain_id}")
def delete_domain(
    org_id: str, domain_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    require_org_member(org_id, user, db, roles=["owner", "admin"])
    d = db.get(Domain, domain_id)
    if not d or str(d.org_id) != org_id:
        raise HTTPException(404, "Domain not found")
    name = d.name
    db.delete(d)
    db.add(AuditLog(org_id=uuid.UUID(str(org_id)), user_id=user.id, action="domain.delete", detail={"name": name}))
    db.commit()
    resync_policy(db)
    return {"deleted": True, "name": name}
