"""API response models (thin views over domain objects)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from argus.domain.models import Claim


class ClaimOut(BaseModel):
    claim_id: str
    claim_type: str
    status: str
    lat: float
    lon: float
    geohash: str
    first_seen: str
    last_updated: str
    verification_score: float
    modalities: list[str]
    summary: str
    severity: float
    n_observations: int
    critic_flags: list[dict]
    plan: list[dict] = Field(default_factory=list)

    @classmethod
    def from_claim(cls, c: Claim) -> ClaimOut:
        return cls(
            claim_id=c.claim_id,
            claim_type=c.claim_type.value,
            status=c.status.value,
            lat=c.location.lat,
            lon=c.location.lon,
            geohash=c.location.geohash,
            first_seen=c.first_seen.isoformat(),
            last_updated=c.last_updated.isoformat(),
            verification_score=c.effective_score(),
            modalities=sorted(m.value for m in c.modalities),
            summary=c.best_summary,
            severity=c.max_severity,
            n_observations=len(c.supporting_observations),
            critic_flags=[f.model_dump() for f in c.critic_flags],
            plan=[p.model_dump() for p in c.plan],
        )


class ClaimDetailOut(ClaimOut):
    # default_factory lets the inherited from_claim() build the base view;
    # the detail endpoint fills these before returning.
    observations: list[dict] = Field(default_factory=list)
    human_review: dict | None = None
    simulation: dict | None = None
    alerts_sent: list[str] = Field(default_factory=list)
    verified_at: str | None = None
    traces: list[dict] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=120)
    decision: Literal["confirm", "reject"]
    note: str = Field(default="", max_length=2000)


class WebhookSubscribe(BaseModel):
    url: str = Field(max_length=2000)
    channel: str = "webhook"  # webhook | slack
    regions: list[Annotated[str, StringConstraints(max_length=12)]] = Field(
        default_factory=list, max_length=20
    )
    claim_types: list[Annotated[str, StringConstraints(max_length=40)]] = Field(
        default_factory=list, max_length=20
    )
    min_severity: float = Field(default=0.5, ge=0.0, le=1.0, allow_inf_nan=False)
