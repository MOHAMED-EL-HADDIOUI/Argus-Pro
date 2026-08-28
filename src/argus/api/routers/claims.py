"""Claim endpoints: list, detail with evidence trail, human review."""

from __future__ import annotations

import math
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from argus.api.deps import get_pipeline, require_token
from argus.api.schemas import ClaimDetailOut, ClaimOut, ReviewRequest
from argus.domain.models import Claim
from argus.pipeline import Pipeline
from argus.store.models import TraceSpanRow

router = APIRouter(prefix="/claims", tags=["claims"])


def _parse_bbox(bbox: str | None) -> tuple[float, float, float, float] | None:
    if not bbox:
        return None
    try:
        lat_min, lat_max, lon_min, lon_max = (float(x) for x in bbox.split(","))
    except ValueError:
        raise HTTPException(400, "bbox must be lat_min,lat_max,lon_min,lon_max") from None
    if not all(math.isfinite(v) for v in (lat_min, lat_max, lon_min, lon_max)):
        raise HTTPException(400, "bbox values must be finite")
    if not (-90 <= lat_min <= lat_max <= 90 and -180 <= lon_min <= lon_max <= 180):
        raise HTTPException(400, "bbox out of range: lat [-90,90], lon [-180,180], min<=max")
    return lat_min, lat_max, lon_min, lon_max


@router.get("")
async def list_claims(
    request: Request,
    status: str | None = Query(None, pattern="^(pending|verified|rejected|escalated)$"),
    claim_type: str | None = Query(None, pattern="^(earthquake|flood|fire|storm|other)$"),
    bbox: str | None = Query(None, description="lat_min,lat_max,lon_min,lon_max"),
    since: datetime | None = None,
    limit: int = Query(200, ge=1, le=1000),
    pipeline: Pipeline = Depends(get_pipeline),
) -> dict:
    claims = await pipeline.repo.list_claims(
        status=status, claim_type=claim_type, bbox=_parse_bbox(bbox), since=since, limit=limit
    )
    return {"count": len(claims), "claims": [ClaimOut.from_claim(c).model_dump() for c in claims]}


@router.get("/{claim_id}")
async def claim_detail(claim_id: str, pipeline: Pipeline = Depends(get_pipeline)) -> ClaimDetailOut:
    claim = await pipeline.repo.get_claim(claim_id)
    if claim is None:
        raise HTTPException(404, "claim not found")
    traces = await pipeline.repo.traces_for_claim(claim_id)
    detail = ClaimDetailOut.from_claim(claim).model_dump()
    detail.update(
        observations=[r.model_dump(mode="json") for r in claim.supporting_observations],
        human_review=claim.human_review.model_dump(mode="json") if claim.human_review else None,
        simulation=claim.simulation,
        alerts_sent=claim.alerts_sent,
        verified_at=claim.verified_at.isoformat() if claim.verified_at else None,
        traces=[
            {"agent_id": t.agent_id, "stage": t.stage, "detail": t.detail, "ts": t.ts.isoformat()}
            for t in traces
        ],
    )
    return ClaimDetailOut(**detail)


def _annotated_observations(claim: Claim, weights: dict[tuple[str, str], float]) -> list[dict]:
    """Each supporting observation annotated with its trust weight and contribution."""
    observations = []
    for ref in claim.supporting_observations:
        weight = weights[(ref.agent_id, claim.claim_type.value)]
        obs = ref.model_dump(mode="json")
        obs["trust_weight"] = round(weight, 4)
        obs["contribution"] = round(weight * ref.confidence, 4)
        observations.append(obs)
    return observations


def _evidence_timeline(traces: list[TraceSpanRow]) -> list[dict]:
    return [
        {"ts": t.ts.isoformat(), "agent_id": t.agent_id, "stage": t.stage, "detail": t.detail}
        for t in traces
    ]


@router.get("/{claim_id}/evidence")
async def claim_evidence(claim_id: str, pipeline: Pipeline = Depends(get_pipeline)) -> dict:
    """Public proof trail: every observation annotated with its trust weight and contribution.

    Read-open by design — this is the audit surface that shows *why* the mesh
    reached a verdict: who observed what, how much each agent was trusted at
    review time, which critic flags fired, and the full trace timeline.
    """
    claim = await pipeline.repo.get_claim(claim_id)
    if claim is None:
        raise HTTPException(404, "claim not found")
    traces = await pipeline.repo.traces_for_claim(claim_id)
    weights = await pipeline.trust.get_many(
        [(r.agent_id, claim.claim_type.value) for r in claim.supporting_observations]
    )
    return {
        "claim_id": claim.claim_id,
        "claim_type": claim.claim_type.value,
        "status": claim.status.value,
        "verification_score": claim.verification_score,
        "penalized_score": claim.penalized_score,
        "effective_score": claim.effective_score(),
        "modalities": sorted(m.value for m in claim.modalities),
        "summary": claim.best_summary,
        "critic_flags": [f.model_dump(mode="json") for f in claim.critic_flags],
        "human_review": claim.human_review.model_dump(mode="json") if claim.human_review else None,
        "alerts_sent": claim.alerts_sent,
        "verified_at": claim.verified_at.isoformat() if claim.verified_at else None,
        "observations": _annotated_observations(claim, weights),
        "timeline": _evidence_timeline(traces),
    }


@router.post("/{claim_id}/review", dependencies=[Depends(require_token)])
async def review_claim(
    claim_id: str, body: ReviewRequest, pipeline: Pipeline = Depends(get_pipeline)
) -> dict:
    claim = await pipeline.mesh.submit_review(claim_id, body.reviewer, body.decision, body.note)
    if claim is None:
        raise HTTPException(404, "claim not found or invalid decision (confirm|reject)")
    return {"ok": True, "claim_id": claim.claim_id, "status": claim.status.value}
