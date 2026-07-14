from __future__ import annotations
from sqlalchemy.orm import Session
from app.config import get_settings
from app.security import hash_password, generate_api_key
from app.models import User, Organization, Membership, Plan, Subscription, ApiKey

settings = get_settings()

PLANS = [
    {
        "id": "starter",
        "name": "Starter Box",
        "price_cents": 9900,
        "domain_limit": 10,
        "monthly_send_limit": 50_000,
        "features": {
            "description": "Single-tenant starter for small agencies",
            "support": "email",
            "streams": True,
        },
    },
    {
        "id": "growth",
        "name": "Growth Box",
        "price_cents": 24900,
        "domain_limit": 40,
        "monthly_send_limit": 250_000,
        "features": {"description": "Higher volume multi-brand agencies", "support": "priority"},
    },
    {
        "id": "pro",
        "name": "Pro Box",
        "price_cents": 49900,
        "domain_limit": 100,
        "monthly_send_limit": 1_000_000,
        "features": {"description": "High volume + dedicated support", "support": "slack"},
    },
]


def ensure_bootstrap(db: Session) -> None:
    for p in PLANS:
        if not db.get(Plan, p["id"]):
            db.add(
                Plan(
                    id=p["id"],
                    name=p["name"],
                    price_cents=p["price_cents"],
                    domain_limit=p["domain_limit"],
                    monthly_send_limit=p["monthly_send_limit"],
                    features=p["features"],
                    stripe_price_id=getattr(settings, f"stripe_price_{p['id']}", "") or "",
                )
            )
    db.commit()

    user = db.query(User).filter(User.email == settings.bootstrap_admin_email).first()
    if user:
        return

    user = User(
        email=settings.bootstrap_admin_email,
        name="Agency Admin",
        password_hash=hash_password(settings.bootstrap_admin_password),
        is_platform_admin=True,
    )
    db.add(user)
    db.flush()
    org = Organization(
        name=settings.bootstrap_org_name,
        slug="demo-agency",
        domain_limit=10,
        monthly_send_limit=50_000,
    )
    db.add(org)
    db.flush()
    db.add(Membership(user_id=user.id, org_id=org.id, role="owner"))
    db.add(Subscription(org_id=org.id, plan_id="starter", status="active"))
    raw, prefix, kh = generate_api_key()
    db.add(
        ApiKey(
            org_id=org.id,
            name="Bootstrap key",
            prefix=prefix,
            key_hash=kh,
            scopes=["send", "domains:read", "domains:write", "messages:read", "webhooks:write"],
        )
    )
    db.commit()
    # store bootstrap key once for operator convenience
    try:
        from pathlib import Path
        Path("/data/policy").mkdir(parents=True, exist_ok=True)
        Path("/data/policy/.bootstrap_api_key").write_text(raw + "\n")
    except Exception:
        pass
    print(f"[bootstrap] admin={settings.bootstrap_admin_email} api_key={raw}", flush=True)
