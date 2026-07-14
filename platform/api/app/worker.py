"""Background worker: webhook delivery + optional DNS re-check queue."""
from __future__ import annotations
import hashlib
import hmac
import json
import time
import httpx
import redis
from datetime import datetime, timezone, timedelta
from app.config import get_settings
from app.db import SessionLocal
from app.models import WebhookEndpoint, WebhookDelivery, Domain
from app.services.dns_verify import verify_domain_dns

settings = get_settings()


def deliver_webhooks(org_id: str, event: str, data: dict) -> None:
    db = SessionLocal()
    try:
        endpoints = (
            db.query(WebhookEndpoint)
            .filter(WebhookEndpoint.org_id == org_id, WebhookEndpoint.enabled.is_(True))
            .all()
        )
        body = {"type": event, "created_at": datetime.now(timezone.utc).isoformat(), "data": data}
        raw = json.dumps(body, separators=(",", ":")).encode()
        for ep in endpoints:
            if event not in (ep.events or []) and "*" not in (ep.events or []):
                continue
            sig = hmac.new(ep.secret.encode(), raw, hashlib.sha256).hexdigest()
            delivery = WebhookDelivery(
                endpoint_id=ep.id, event_type=event, payload=body, attempts=1
            )
            try:
                with httpx.Client(timeout=15.0) as client:
                    r = client.post(
                        ep.url,
                        content=raw,
                        headers={
                            "Content-Type": "application/json",
                            "X-Kumo-Signature": sig,
                            "X-Kumo-Event": event,
                        },
                    )
                delivery.status_code = r.status_code
                delivery.success = 200 <= r.status_code < 300
                if not delivery.success:
                    delivery.last_error = r.text[:500]
                    delivery.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=5)
            except Exception as e:
                delivery.success = False
                delivery.last_error = str(e)
                delivery.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=5)
            db.add(delivery)
        db.commit()
    finally:
        db.close()


def recheck_pending_domains() -> None:
    db = SessionLocal()
    try:
        pending = (
            db.query(Domain)
            .filter(Domain.status.in_(["pending", "failed", "verifying"]))
            .limit(50)
            .all()
        )
        for d in pending:
            result = verify_domain_dns(
                d.name,
                public_ip=settings.public_ip,
                selector=d.selector,
                dkim_public=d.dkim_public,
            )
            d.spf_ok = result["spf_ok"]
            d.dkim_ok = result["dkim_ok"]
            d.dmarc_ok = result["dmarc_ok"]
            d.check_detail = result["detail"]
            d.last_checked_at = datetime.now(timezone.utc)
            if result["spf_ok"] and result["dkim_ok"]:
                d.status = "verified"
            elif d.status != "pending":
                d.status = "failed"
        db.commit()
    finally:
        db.close()


def main() -> None:
    print("[worker] starting", flush=True)
    r = redis.from_url(settings.redis_url)
    last_dns = 0.0
    while True:
        try:
            item = r.brpop("webhook_jobs", timeout=5)
            if item:
                _, raw = item
                job = json.loads(raw)
                deliver_webhooks(job["org_id"], job["event"], job["data"])
            now = time.time()
            if now - last_dns > 300:
                recheck_pending_domains()
                last_dns = now
        except Exception as e:
            print("[worker] error", e, flush=True)
            time.sleep(2)


if __name__ == "__main__":
    main()
