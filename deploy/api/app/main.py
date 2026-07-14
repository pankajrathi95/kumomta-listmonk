from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.requests import Request

from .auth import require_api_key
from .config import get_settings
from . import domain_admin
from .domains_store import (
    get_domain_entry,
    helo_hostname,
    is_domain_allowed,
    list_domain_names,
    load_registry,
    public_ip,
)
from .mail import build_kumo_payload, inject_via_kumo, new_message_id, now_iso, parse_from
from .models import DomainInfo, DomainRecord, SendEmailRequest, SendEmailResponse

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

app = FastAPI(
    title="Kumo Send API",
    description=(
        "Resend-compatible multi-domain email API + browser UI for domain configuration. "
        "Manage domains at /manage"
    ),
    version="1.2.0",
)


class AddDomainBody(BaseModel):
    name: str = Field(..., description="Sending domain, e.g. example.com")
    helo_hostname: Optional[str] = Field(
        default=None, description="Optional shared EHLO if not already set"
    )


class SharedSettingsBody(BaseModel):
    public_ip: Optional[str] = None
    helo_hostname: Optional[str] = None


@app.get("/healthz")
async def healthz():
    settings = get_settings()
    try:
        detail = domain_admin.list_domains_detail()
        n = len(detail.get("domains") or [])
    except Exception:
        n = len(list_domain_names(settings))
    return {"ok": True, "service": settings.service_name, "domains": n}


@app.get("/manage", response_class=HTMLResponse)
@app.get("/send/manage", response_class=HTMLResponse)
async def manage_ui(request: Request):
    """Browser UI to add/configure sending domains."""
    return TEMPLATES.TemplateResponse("manage.html", {"request": request})


@app.post("/emails", response_model=SendEmailResponse)
@app.post("/api/emails", response_model=SendEmailResponse)
async def send_email(
    body: SendEmailRequest,
    _key: str = Depends(require_api_key),
):
    settings = get_settings()
    message_id = new_message_id()
    try:
        payload = build_kumo_payload(body, settings, message_id)
    except PermissionError as e:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"statusCode": 403, "message": str(e), "name": "validation_error"},
        ) from e
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"statusCode": 422, "message": str(e), "name": "validation_error"},
        ) from e

    try:
        result = await inject_via_kumo(payload, settings)
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"statusCode": 502, "message": str(e), "name": "application_error"},
        ) from e

    fail = int(result.get("fail_count") or 0)
    if fail and not int(result.get("success_count") or 0):
        errors = result.get("errors") or ["injection failed"]
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "statusCode": 422,
                "message": "; ".join(map(str, errors)),
                "name": "validation_error",
            },
        )

    _, from_email = parse_from(body.from_)
    to_list = body.to if isinstance(body.to, list) else [body.to]
    return JSONResponse(
        status_code=200,
        content={
            "id": message_id,
            "from": from_email,
            "to": to_list,
            "created_at": now_iso(),
        },
    )


@app.get("/domains")
@app.get("/api/domains")
async def list_domains(
    _key: str = Depends(require_api_key),
    detail: bool = Query(False, description="Include DNS records for UI"),
):
    settings = get_settings()
    try:
        data = domain_admin.list_domains_detail()
    except Exception:
        # fallback read-only
        reg = load_registry()
        data = {
            "public_ip": public_ip(settings),
            "helo_hostname": helo_hostname(settings),
            "domains": [
                {
                    "id": n,
                    "name": n,
                    "status": "configured",
                    "records": [],
                }
                for n in list_domain_names(settings)
            ],
        }

    if detail:
        return data

    # Resend-like list shape
    domains = []
    for d in data.get("domains") or []:
        domains.append(
            DomainInfo(
                id=d.get("id") or d.get("name"),
                name=d.get("name"),
                status=d.get("status") or "configured",
                created_at=d.get("created_at") or now_iso(),
                region=d.get("region") or "azure",
                records=[DomainRecord(**r) for r in (d.get("records") or [])],
            ).model_dump()
        )
    return {
        "object": "list",
        "data": domains,
        "public_ip": data.get("public_ip"),
        "helo_hostname": data.get("helo_hostname"),
        "manage_ui": "/manage",
    }


@app.post("/domains", status_code=201)
@app.post("/api/domains", status_code=201)
async def create_domain(body: AddDomainBody, _key: str = Depends(require_api_key)):
    try:
        entry = domain_admin.add_domain(body.name, helo_hostname=body.helo_hostname)
    except ValueError as e:
        raise HTTPException(
            status_code=422,
            detail={"statusCode": 422, "message": str(e), "name": "validation_error"},
        ) from e
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={"statusCode": 500, "message": str(e), "name": "application_error"},
        ) from e
    return entry


@app.put("/domains/settings")
@app.put("/api/domains/settings")
async def update_shared_settings(
    body: SharedSettingsBody, _key: str = Depends(require_api_key)
):
    return domain_admin.set_shared_settings(
        public_ip=body.public_ip, helo_hostname=body.helo_hostname
    )


@app.post("/domains/apply")
@app.post("/api/domains/apply")
async def apply_domains(_key: str = Depends(require_api_key)):
    """Rewrite policy files and restart kumod so DKIM is live."""
    return domain_admin.apply_config()


@app.get("/domains/{domain}")
@app.get("/api/domains/{domain}")
async def get_domain(domain: str, _key: str = Depends(require_api_key)):
    d = domain.lower()
    try:
        data = domain_admin.list_domains_detail()
    except Exception:
        data = {"domains": []}
    for entry in data.get("domains") or []:
        if entry.get("name", "").lower() == d:
            return entry
    # fallback
    settings = get_settings()
    if d not in list_domain_names(settings) and not is_domain_allowed(d, settings):
        raise HTTPException(
            status_code=404,
            detail={"statusCode": 404, "message": "Domain not found", "name": "not_found"},
        )
    reg = load_registry()
    return {
        "id": d,
        "name": d,
        "status": "configured",
        "records": domain_admin.dns_records_for(d, reg, get_domain_entry(d)),
    }


@app.delete("/domains/{domain}")
@app.delete("/api/domains/{domain}")
async def remove_domain(domain: str, _key: str = Depends(require_api_key)):
    try:
        ok = domain_admin.delete_domain(domain)
    except ValueError as e:
        raise HTTPException(
            status_code=422,
            detail={"statusCode": 422, "message": str(e), "name": "validation_error"},
        ) from e
    if not ok:
        raise HTTPException(
            status_code=404,
            detail={"statusCode": 404, "message": "Domain not found", "name": "not_found"},
        )
    return {"deleted": True, "name": domain.lower()}


@app.get("/")
async def root():
    settings = get_settings()
    return {
        "name": "Kumo Send API",
        "multi_domain": True,
        "manage_ui": "/manage",
        "domains": list_domain_names(settings),
        "compatible_with": "Resend-like POST /emails + domain admin UI",
        "docs": "/docs",
        "health": "/healthz",
    }
