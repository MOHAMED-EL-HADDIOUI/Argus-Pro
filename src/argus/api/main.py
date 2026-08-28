"""FastAPI service — public transparency API + operator endpoints.

Reads are public and rate-limited (transparency is the point); writes
(human review, webhook registration) require ``X-API-Token`` when
``ARGUS_API_TOKEN`` is configured.
"""

from __future__ import annotations

import asyncio
import contextlib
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
# Stricter budgets for endpoints that mutate state or create outbound work.
_ROUTE_LIMITS: dict[str, int] = {
    "/alerts/subscribe": 10,
}


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Minimal sliding-window limiter — no external dependency.

    Single-process by design (documented limitation); behind a reverse proxy
    set ARGUS_API_TRUSTED_PROXY_DEPTH to recover the real client IP from
    X-Forwarded-For instead of collapsing everyone into the proxy's bucket.
    """

    def __init__(self, app, settings: Settings | None = None) -> None:
        super().__init__(app)
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._xff_depth = settings.api.trusted_proxy_depth if settings else 0

    def _client_ip(self, request: Request) -> str:
        if self._xff_depth > 0:
            xff = request.headers.get("x-forwarded-for", "")
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            if len(parts) >= self._xff_depth:
                return parts[-self._xff_depth]
        return request.client.host if request.client else "unknown"

    async def dispatch(self, request: Request, call_next):
        ip = self._client_ip(request)
        now = time.monotonic()
        # Bound the key set: eviction keeps the dict O(active clients).
        if len(self._hits) > 50_000:
            self._hits.clear()
        hits = self._hits[ip]
        while hits and now - hits[0] > _WINDOW_S:
            hits.popleft()
        route_limit = _ROUTE_LIMITS.get(request.url.path, _RATE_LIMIT)
        if len(hits) >= route_limit:
            return JSONResponse({"detail": "rate limit exceeded"}, status_code=429)
        hits.append(now)
        return await call_next(request)


def _log_posture_warnings(settings: Settings) -> None:
    """Fail-loud posture checks — visible at startup, not discovered in an incident."""
    if not settings.api.token:
        if settings.api.allow_open_writes:
            logger.warning(
                "writes are OPEN (ARGUS_ALLOW_OPEN_WRITES=1) — never expose this deployment"
            )
        else:
            logger.info("write endpoints disabled (set ARGUS_API_TOKEN to enable)")
    if not settings.alerts.hmac_configured:
        logger.warning(
            "ARGUS_ALERTS_HMAC_SECRET left at default 'change-me' — webhook signatures are forgeable"
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    _log_posture_warnings(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pipeline = Pipeline(settings)
        await pipeline.setup()
        app.state.pipeline = pipeline
        app.state.settings = settings
        maintenance = asyncio.create_task(_maintenance(pipeline))
        yield
        # Reap the cancelled task BEFORE tearing down store/bus: otherwise a
        # cancellation landing mid-query can leave an in-flight aiosqlite
        # operation racing engine disposal (intermittent shutdown hang).
        maintenance.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await maintenance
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
        # No wildcard fallback: an empty config means no browser origin may
        # call the API cross-origin (server-to-server reads still work).
        allow_origins=settings.api.origins,
        allow_methods=["GET", "POST", "HEAD"],
        allow_headers=["Content-Type", "X-API-Token"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(RateLimitMiddleware, settings=settings)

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
