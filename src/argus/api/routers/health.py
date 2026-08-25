"""Liveness/readiness."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request) -> dict:
    pipeline = request.app.state.pipeline
    counts = await pipeline.repo.claim_counts()
    return {
        "status": "ok",
        "service": "argus-api",
        "version": "0.1.0",
        "claims": counts,
        "connectors": len(pipeline.connectors),
        "agents": [a.agent_id for a in pipeline.agents],
    }
