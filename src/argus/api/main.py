"""FastAPI service — public transparency API + operator endpoints.

Reads are public and rate-limited (transparency is the point); writes
(human review, webhook registration) require ``X-API-Token`` when
``ARGUS_API_TOKEN`` is configured.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware

from argus.api.routers import agents, alerts, claims, health, stream
from argus.config import Settings, get_settings
from argus.observability.logging import configure_logging
from argus.pipeline import Pipeline

logger = logging.getLogger(__name__)

DESCRIPTION = """
Public evidence-trail API for ARGUS, the multi-agent crisis intelligence platform.

* `/claims` — verified / pending / escalated / rejected crisis claims with full evidence
* `/stream/claims` — WebSocket live feed
* `/agents/{id}/trust` — adaptive trust scores per agent and claim type
* `/metrics` — Prometheus
"""

_RATE_LIMIT = 240  # requests/min per client IP
_WINDOW_S = 60.0


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Minimal sliding-window limiter — no external dependency."""

    def __init__(self, app) -> None:
        super().__init__(app)
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        hits = self._hits[ip]
        while hits and now - hits[0] > _WINDOW_S:
            hits.popleft()
        if len(hits) >= _RATE_LIMIT:
            return JSONResponse({"detail": "rate limit exceeded"}, status_code=429)
        hits.append(now)
        return await call_next(request)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pipeline = Pipeline(settings)
        await pipeline.setup()
        app.state.pipeline = pipeline
        app.state.settings = settings
        maintenance = asyncio.create_task(_maintenance(pipeline))
        yield
        maintenance.cancel()
        await pipeline.close()

    app = FastAPI(
        title="ARGUS API",
        description=DESCRIPTION,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api.origins or ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(RateLimitMiddleware)

    app.include_router(health.router)
    app.include_router(claims.router)
    app.include_router(agents.router)
    app.include_router(alerts.router)
    app.include_router(stream.router)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> PlainTextResponse:
        return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


async def _maintenance(pipeline: Pipeline) -> None:
    """Expiry + planning loop shared by the API process."""
    while True:
        try:
            await pipeline.mesh.expire_stale()
            await pipeline.planner.plan_and_attach(pipeline.repo, pipeline.bus)
        except Exception:  # noqa: BLE001
            logger.exception("api maintenance iteration failed")
        await asyncio.sleep(60.0)
