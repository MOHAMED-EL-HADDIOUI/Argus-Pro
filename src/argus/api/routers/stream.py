"""WebSocket live claim feed for the dashboard."""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, WebSocketException

from argus.api.schemas import ClaimOut
from argus.bus.topics import TOPICS
from argus.observability.metrics import WS_CONNECTIONS
from argus.pipeline import Pipeline

router = APIRouter(tags=["stream"])
logger = logging.getLogger(__name__)

_ws_per_ip: dict[str, set[WebSocket]] = defaultdict(set)


def _client_ip(ws: WebSocket) -> str:
    return ws.client.host if ws.client else "unknown"


@router.websocket("/stream/claims")
async def stream_claims(ws: WebSocket) -> None:
    pipeline: Pipeline = ws.app.state.pipeline
    limit = getattr(pipeline.settings.api, "ws_per_ip", 5)
    ip = _client_ip(ws)
    # The HTTP rate limiter never sees websocket scopes, so the edge is
    # guarded here: cap concurrent connections per client IP.
    if len(_ws_per_ip[ip]) >= limit:
        raise WebSocketException(code=1013)  # try again later
    await ws.accept()
    _ws_per_ip[ip].add(ws)
    WS_CONNECTIONS.inc()
    unsub = None
    try:
        # Snapshot first so a fresh client has the current picture.
        # The initial send can race a client disconnect (tab closed / HMR reload)
        # — treat that as a graceful close, not an ERROR in the ASGI logs.
        def _to_frontend_claim(raw: dict) -> dict:
            """Flatten the bus/DB Claim shape to the frontend ClaimOut shape.

            The bus publishes Claim.model_dump (nested location), but the
            dashboard expects top-level lat/lon/geohash (ClaimOut)."""
            if "lat" in raw and "location" not in raw:
                return raw
            loc = raw.get("location") or {}
            out = dict(raw)
            out["lat"] = loc.get("lat", raw.get("lat"))
            out["lon"] = loc.get("lon", raw.get("lon"))
            out["geohash"] = loc.get("geohash", raw.get("geohash", ""))
            # WS snapshot should mirror REST ClaimOut where possible, but keep
            # extra fields (transition, decision_reason) harmlessly.
            return out

        try:
            claims = await pipeline.repo.list_claims(limit=300)
            await ws.send_text(
                json.dumps(
                    {
                        "type": "snapshot",
                        "claims": [ClaimOut.from_claim(c).model_dump() for c in claims],
                    },
                    default=str,
                )
            )
        except (WebSocketDisconnect, RuntimeError):
            return
        except Exception as e:
            # uvicorn raises ClientDisconnected (not a Starlette subclass) on
            # a race disconnect during send — also graceful.
            if "ClientDisconnected" in type(e).__name__ or "WebSocketDisconnect" in type(e).__name__:
                return
            raise
        queue_done: asyncio.Queue = asyncio.Queue()

        async def pump() -> None:
            nonlocal unsub
            stream = pipeline.bus.subscribe(
                [
                    TOPICS.claims_verified,
                    TOPICS.claims_escalated,
                    TOPICS.claims_pending,
                    TOPICS.claims_rejected,
                ],
                f"ws-{id(ws)}",
            )
            unsub = getattr(stream, "unsubscribe", None)
            async for msg in stream:
                await queue_done.put(msg.value)
            await queue_done.put(None)

        task = asyncio.create_task(pump())
        try:
            while True:
                value = await queue_done.get()
                if value is None:
                    break
                # Normalize the bus payload (nested location) to the flattened
                # shape the dashboard's Claim type expects.
                if isinstance(value, dict):
                    value = _to_frontend_claim(value)
                try:
                    await ws.send_text(
                        json.dumps({"type": "claim_update", "claim": value}, default=str)
                    )
                except (WebSocketDisconnect, RuntimeError):
                    break
                except Exception as e:
                    if "ClientDisconnected" in type(e).__name__ or "WebSocketDisconnect" in type(e).__name__:
                        break
                    raise
        except (WebSocketDisconnect, RuntimeError):
            pass
        except Exception as e:
            if "ClientDisconnected" in type(e).__name__ or "WebSocketDisconnect" in type(e).__name__:
                pass
            else:
                raise
        finally:
            task.cancel()
            if unsub is not None:
                unsub()  # stop feeding this socket's queues (memory-leak guard)
    finally:
        _ws_per_ip[ip].discard(ws)
        WS_CONNECTIONS.dec()
        if not _ws_per_ip[ip]:
            _ws_per_ip.pop(ip, None)
