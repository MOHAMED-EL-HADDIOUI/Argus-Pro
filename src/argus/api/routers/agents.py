"""Agent trust endpoints — the adaptive-weights transparency surface."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from argus.api.deps import get_pipeline
from argus.pipeline import Pipeline

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("")
async def list_agents(pipeline: Pipeline = Depends(get_pipeline)) -> dict:
    return {
        "agents": [
            {
                "agent_id": a.agent_id,
                "modality": a.modality,
                "input_topic": a.input_topic,
            }
            for a in pipeline.agents
        ]
    }


def _trust_score_rows(rows) -> list[dict]:
    return [
        {
            "claim_type": r.claim_type,
            "weight": r.weight,
            "updates": r.updates,
            "last_outcome": r.last_outcome,
        }
        for r in rows
    ]


def _default_scores(claim_type: str | None, default: float) -> list[dict]:
    # Unknown agent: report the default prior rather than 404 — trust is
    # meaningful even before any updates.
    return [
        {
            "claim_type": claim_type or "*",
            "weight": default,
            "updates": 0,
            "note": "default prior",
        }
    ]


@router.get("/trust")
async def all_trust(pipeline: Pipeline = Depends(get_pipeline)) -> dict:
    rows = await pipeline.repo.all_trust()
    return {
        "trust_scores": [
            {
                "agent_id": r.agent_id,
                "claim_type": r.claim_type,
                "weight": r.weight,
                "updates": r.updates,
                "last_outcome": r.last_outcome,
            }
            for r in rows
        ]
    }


@router.get("/{agent_id}/trust")
async def agent_trust(
    agent_id: str,
    claim_type: str | None = Query(None),
    pipeline: Pipeline = Depends(get_pipeline),
) -> dict:
    rows = [r for r in await pipeline.repo.all_trust() if r.agent_id == agent_id]
    if claim_type:
        rows = [r for r in rows if r.claim_type == claim_type]
    scores = (
        _trust_score_rows(rows)
        if rows
        else _default_scores(claim_type, pipeline.settings.verification.trust_default)
    )
    return {"agent_id": agent_id, "scores": scores}
