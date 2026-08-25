"""WebSocket live claim feed for the dashboard."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from argus.bus.topics import TOPICS
from argus.pipeline import Pipeline

router = APIRouter(tags=["stream"])
logger = logging.getLogger(__name__)


@router.websocket("/stream/claims")
async def stream_claims(ws: WebSocket) -> None:
    pipeline: Pipeline = ws.app.state.pipeline
    await ws.accept()
    # Snapshot first so a fresh client has the current picture.
    claims = await pipeline.repo.list_claims(limit=300)
    await ws.send_text(
        json.dumps(
            {
                "type": "snapshot",
                "claims": [c.model_dump(mode="json") for c in claims],
            },
            default=str,
        )
    )
    queue_done = asyncio.Queue()

    async def pump() -> None:
        stream = pipeline.bus.subscribe(
            [TOPICS.claims_verified, TOPICS.claims_escalated, TOPICS.claims_pending, TOPICS.claims_rejected],
            f"ws-{id(ws)}",
        )
        async for msg in stream:
            await queue_done.put(msg.value)
        await queue_done.put(None)

    task = asyncio.create_task(pump())
    try:
        while True:
            value = await queue_done.get()
            if value is None:
                break
            await ws.send_text(json.dumps({"type": "claim_update", "claim": value}, default=str))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        task.cancel()
