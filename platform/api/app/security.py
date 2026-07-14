from __future__ import annotations
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
import uuid
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from app.config import get_settings
from app.db import get_db
from app.models import User, ApiKey, Membership, Organization

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer = HTTPBearer(auto_error=False)
settings = get_settings()


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def create_access_token(sub: str, extra: Optional[dict] = None) -> str:
    payload: dict[str, Any] = {
        "sub": sub,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes),
        "type": "user",
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except JWTError as e:
        raise HTTPException(status_code=401, detail="Invalid token") from e


def hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Returns full_key, prefix, hash."""
    raw = "re_" + secrets.token_urlsafe(32)
    prefix = raw[:12]
    return raw, prefix, hash_api_key(raw)


def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not creds or creds.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Not authenticated")
    data = decode_token(creds.credentials)
    if data.get("type") != "user":
        raise HTTPException(status_code=401, detail="User token required")
    user = db.get(User, uuid.UUID(data["sub"]))
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def get_api_key_auth(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> tuple[ApiKey, Organization]:
    if not creds or creds.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Missing API key")
    token = creds.credentials
    if not token.startswith("re_"):
        raise HTTPException(status_code=401, detail="Invalid API key")
    prefix = token[:12]
    candidates = db.query(ApiKey).filter(ApiKey.prefix == prefix, ApiKey.revoked_at.is_(None)).all()
    h = hash_api_key(token)
    key = next((k for k in candidates if k.key_hash == h), None)
    if not key:
        raise HTTPException(status_code=401, detail="Invalid API key")
    org = db.get(Organization, key.org_id)
    if not org:
        raise HTTPException(status_code=401, detail="Org missing")
    key.last_used_at = datetime.now(timezone.utc)
    db.commit()
    return key, org


def require_org_member(org_id: str, user: User, db: Session, roles: Optional[list] = None) -> Membership:
    oid = uuid.UUID(str(org_id))
    m = (
        db.query(Membership)
        .filter(Membership.org_id == oid, Membership.user_id == user.id)
        .first()
    )
    if not m and not user.is_platform_admin:
        raise HTTPException(status_code=403, detail="Not a member of this organization")
    if roles and m and getattr(m.role, 'value', m.role) not in roles and not user.is_platform_admin:
        raise HTTPException(status_code=403, detail="Insufficient role")
    if not m and user.is_platform_admin:
        # synthetic owner for platform admin
        m = Membership(user_id=user.id, org_id=oid, role="owner")
    return m
