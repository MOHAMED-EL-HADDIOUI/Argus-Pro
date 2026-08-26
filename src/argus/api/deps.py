"""Shared FastAPI dependencies."""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, Request

from argus.config import Settings
from argus.pipeline import Pipeline


def get_pipeline(request: Request) -> Pipeline:
    return request.app.state.pipeline


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def writes_open(settings: Settings) -> bool:
    """True only when an operator explicitly opted into unauthenticated writes.

    Fail-closed by default: review/webhook endpoints are disabled until either
    ARGUS_API_TOKEN is set or ARGUS_ALLOW_OPEN_WRITES=1 is set explicitly.
    """
    return bool(getattr(settings.api, "allow_open_writes", False)) and not settings.api.token


def require_token(
    request: Request,
    x_api_token: str | None = Header(default=None, alias="X-API-Token"),
) -> None:
    """Write-endpoint auth. Constant-time compare; refuses unconfigured deploys."""
    settings: Settings = request.app.state.settings
    if not settings.api.token and not settings.api.allow_open_writes:
        raise HTTPException(
            status_code=503,
            detail="writes disabled: set ARGUS_API_TOKEN (or ARGUS_ALLOW_OPEN_WRITES=1 for local dev)",
        )
    if settings.api.token:
        supplied = x_api_token or ""
        if not hmac.compare_digest(supplied.encode(), settings.api.token.encode()):
            raise HTTPException(status_code=401, detail="invalid or missing X-API-Token")
