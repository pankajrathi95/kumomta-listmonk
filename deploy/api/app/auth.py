from __future__ import annotations

from fastapi import Header, HTTPException, status

from .config import get_settings


async def require_api_key(authorization: str | None = Header(default=None)) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"statusCode": 401, "message": "Missing API key", "name": "missing_api_key"},
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"statusCode": 401, "message": "Invalid Authorization header", "name": "invalid_api_key"},
        )
    settings = get_settings()
    if token not in settings.api_key_set:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"statusCode": 401, "message": "Invalid API key", "name": "invalid_api_key"},
        )
    return token
