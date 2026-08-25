"""Shared FastAPI dependencies."""

from __future__ import annotations

from fastapi import Header, HTTPException, Request

from argus.config import Settings
from argus.pipeline import Pipeline


def get_pipeline(request: Request) -> Pipeline:
    return request.app.state.pipeline


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def require_token(
    request: Request,
    x_api_token: str | None = Header(default=None, alias="X-API-Token"),
) -> None:
    """Write-endpoint auth. No-op unless ARGUS_API_TOKEN is configured."""
    settings: Settings = request.app.state.settings
    if settings.api.token and x_api_token != settings.api.token:
        raise HTTPException(status_code=401, detail="invalid or missing X-API-Token")
