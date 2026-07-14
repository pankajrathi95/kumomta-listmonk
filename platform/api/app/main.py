from __future__ import annotations
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import get_settings
from app.db import SessionLocal
from app.services.bootstrap import ensure_bootstrap
from app.routers import auth, orgs, domains, send, keys_webhooks, billing

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = SessionLocal()
    try:
        ensure_bootstrap(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Kumo Agency SaaS",
    description="Agency multi-domain email platform — transactional API + campaigns + DNS verification",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/v1")
app.include_router(orgs.router, prefix="/v1")
app.include_router(domains.router, prefix="/v1")
app.include_router(keys_webhooks.router, prefix="/v1")
app.include_router(billing.router, prefix="/v1")
# Resend-compatible send paths at root too
app.include_router(send.router)
app.include_router(send.router, prefix="/v1")


@app.get("/healthz")
def healthz():
    return {"ok": True, "service": "kumo-agency-saas", "version": "1.0.0"}


@app.get("/")
def root():
    return {
        "name": "Kumo Agency SaaS",
        "docs": "/docs",
        "dashboard": settings.app_url,
        "api": "/v1",
        "send": "POST /emails",
    }
