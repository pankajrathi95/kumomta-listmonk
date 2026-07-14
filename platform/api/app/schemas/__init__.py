from pydantic import BaseModel, EmailStr, Field
from typing import Optional, Any
from uuid import UUID
from datetime import datetime


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    name: str = ""
    org_name: str = Field(min_length=2)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict
    org: dict


class DomainCreate(BaseModel):
    name: str
    stream: str = "marketing"  # transactional | marketing


class DomainOut(BaseModel):
    id: UUID
    name: str
    stream: str
    status: str
    selector: str
    spf_ok: bool
    dkim_ok: bool
    dmarc_ok: bool
    dkim_public: str
    records: list[dict] = []
    last_checked_at: Optional[datetime] = None
    check_detail: dict = {}

    class Config:
        from_attributes = True


class SendEmailIn(BaseModel):
    from_: str = Field(..., alias="from")
    to: list[str] | str
    subject: str
    html: Optional[str] = None
    text: Optional[str] = None
    reply_to: Optional[str] = None
    headers: Optional[dict[str, str]] = None
    stream: Optional[str] = None

    model_config = {"populate_by_name": True}


class ApiKeyCreate(BaseModel):
    name: str = "Default"
    scopes: list[str] = ["send", "domains:read", "messages:read"]


class WebhookCreate(BaseModel):
    url: str
    events: list[str] = [
        "email.queued",
        "email.sent",
        "email.delivered",
        "email.bounced",
        "email.failed",
        "email.complained",
    ]


class SuppressionCreate(BaseModel):
    email: EmailStr
    reason: str = "manual"
