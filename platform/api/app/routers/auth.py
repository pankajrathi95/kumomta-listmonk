from __future__ import annotations
import uuid
import re
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import User, Organization, Membership, Subscription, ApiKey
from app.schemas import RegisterIn, LoginIn, TokenOut
from app.security import hash_password, verify_password, create_access_token, generate_api_key, get_current_user

router = APIRouter(prefix="/auth", tags=["auth"])


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:60] or "org"


@router.post("/register", response_model=TokenOut)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == body.email.lower()).first():
        raise HTTPException(400, "Email already registered")
    user = User(
        email=body.email.lower(),
        name=body.name or body.email.split("@")[0],
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()
    base = slugify(body.org_name)
    slug = base
    i = 1
    while db.query(Organization).filter(Organization.slug == slug).first():
        slug = f"{base}-{i}"
        i += 1
    org = Organization(name=body.org_name, slug=slug)
    db.add(org)
    db.flush()
    db.add(Membership(user_id=user.id, org_id=org.id, role="owner"))
    db.add(Subscription(org_id=org.id, plan_id="starter", status="trialing"))
    raw, prefix, kh = generate_api_key()
    db.add(ApiKey(org_id=org.id, name="Default", prefix=prefix, key_hash=kh))
    db.commit()
    token = create_access_token(str(user.id))
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": str(user.id), "email": user.email, "name": user.name},
        "org": {"id": str(org.id), "name": org.name, "slug": org.slug},
        "bootstrap_api_key": raw,
    }


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    m = db.query(Membership).filter(Membership.user_id == user.id).first()
    org = db.get(Organization, m.org_id) if m else None
    token = create_access_token(str(user.id))
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": str(user.id), "email": user.email, "name": user.name, "is_platform_admin": user.is_platform_admin},
        "org": {"id": str(org.id), "name": org.name, "slug": org.slug} if org else {},
    }


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    memberships = db.query(Membership).filter(Membership.user_id == user.id).all()
    orgs = []
    for m in memberships:
        o = db.get(Organization, m.org_id)
        if o:
            orgs.append({"id": str(o.id), "name": o.name, "slug": o.slug, "role": m.role})
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "is_platform_admin": user.is_platform_admin,
        "organizations": orgs,
    }
