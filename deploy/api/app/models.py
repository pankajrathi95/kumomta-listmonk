from __future__ import annotations

from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator


class EmailAttachment(BaseModel):
    filename: str
    content: str  # base64
    content_type: Optional[str] = None


class SendEmailRequest(BaseModel):
    """Subset of Resend POST /emails body."""

    from_: str = Field(..., alias="from", description="Name <email@domain> or email@domain")
    to: Union[List[str], str]
    subject: str
    html: Optional[str] = None
    text: Optional[str] = None
    cc: Optional[Union[List[str], str]] = None
    bcc: Optional[Union[List[str], str]] = None
    reply_to: Optional[Union[List[str], str]] = Field(default=None, alias="reply_to")
    headers: Optional[Dict[str, str]] = None
    tags: Optional[List[Dict[str, str]]] = None
    attachments: Optional[List[EmailAttachment]] = None

    model_config = {"populate_by_name": True}

    @field_validator("to", "cc", "bcc", "reply_to", mode="before")
    @classmethod
    def coerce_list(cls, v: Any) -> Optional[List[str]]:
        if v is None:
            return None
        if isinstance(v, str):
            return [v]
        return list(v)


class SendEmailResponse(BaseModel):
    id: str
    from_: str = Field(..., alias="from")
    to: List[str]
    created_at: str

    model_config = {"populate_by_name": True}


class DomainRecord(BaseModel):
    record: str
    name: str
    type: str
    value: str
    ttl: str = "Auto"
    status: str = "pending"
    priority: Optional[int] = None


class DomainInfo(BaseModel):
    id: str
    name: str
    status: str
    created_at: str
    region: str = "azure"
    records: List[DomainRecord] = []


class ErrorBody(BaseModel):
    statusCode: int
    message: str
    name: str = "validation_error"
