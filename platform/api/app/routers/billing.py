from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import User, Plan, Subscription, Organization
from app.security import get_current_user, require_org_member
from app.config import get_settings

router = APIRouter(tags=["billing"])
settings = get_settings()


@router.get("/plans")
def list_plans(db: Session = Depends(get_db)):
    plans = db.query(Plan).order_by(Plan.price_cents.asc()).all()
    return {
        "data": [
            {
                "id": p.id,
                "name": p.name,
                "price_cents": p.price_cents,
                "price_display": f"${p.price_cents/100:.0f}/mo per box",
                "domain_limit": p.domain_limit,
                "monthly_send_limit": p.monthly_send_limit,
                "features": p.features,
            }
            for p in plans
        ],
        "note": "A 'box' is one dedicated single-tenant stack (this deployment) for one agency.",
    }


@router.post("/orgs/{org_id}/billing/checkout")
def checkout(org_id: str, plan_id: str = "growth", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_org_member(org_id, user, db, roles=["owner", "admin"])
    plan = db.get(Plan, plan_id)
    if not plan:
        raise HTTPException(404, "Plan not found")
    org = db.get(Organization, uuid.UUID(str(org_id)))
    if not settings.stripe_secret_key or not plan.stripe_price_id:
        # Manual upgrade path for self-hosted / no Stripe
        sub = db.query(Subscription).filter(Subscription.org_id == uuid.UUID(str(org_id))).first()
        if not sub:
            sub = Subscription(org_id=org_id, plan_id=plan_id, status="active")
            db.add(sub)
        else:
            sub.plan_id = plan_id
            sub.status = "active"
        org.domain_limit = plan.domain_limit
        org.monthly_send_limit = plan.monthly_send_limit
        db.commit()
        return {
            "mode": "manual",
            "message": f"Upgraded to {plan.name} (Stripe not configured). Limits applied.",
            "plan_id": plan.id,
        }

    import stripe
    stripe.api_key = settings.stripe_secret_key
    sub = db.query(Subscription).filter(Subscription.org_id == uuid.UUID(str(org_id))).first()
    customer = sub.stripe_customer_id if sub else None
    if not customer:
        c = stripe.Customer.create(email=user.email, metadata={"org_id": org_id})
        customer = c.id
        if sub:
            sub.stripe_customer_id = customer
            db.commit()
    session = stripe.checkout.Session.create(
        mode="subscription",
        customer=customer,
        line_items=[{"price": plan.stripe_price_id, "quantity": 1}],
        success_url=f"{settings.app_url}/settings/billing?success=1",
        cancel_url=f"{settings.app_url}/settings/billing?canceled=1",
        metadata={"org_id": org_id, "plan_id": plan_id},
    )
    return {"mode": "stripe", "checkout_url": session.url}


@router.post("/billing/stripe-webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    if not settings.stripe_secret_key:
        return {"ok": True, "ignored": True}
    import stripe
    stripe.api_key = settings.stripe_secret_key
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig, settings.stripe_webhook_secret)
    except Exception as e:
        raise HTTPException(400, str(e))
    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        org_id = session.get("metadata", {}).get("org_id")
        plan_id = session.get("metadata", {}).get("plan_id")
        if org_id and plan_id:
            plan = db.get(Plan, plan_id)
            org = db.get(Organization, uuid.UUID(str(org_id)))
            sub = db.query(Subscription).filter(Subscription.org_id == uuid.UUID(str(org_id))).first()
            if sub and plan and org:
                sub.plan_id = plan_id
                sub.status = "active"
                sub.stripe_subscription_id = session.get("subscription") or ""
                org.domain_limit = plan.domain_limit
                org.monthly_send_limit = plan.monthly_send_limit
                db.commit()
    return {"ok": True}
