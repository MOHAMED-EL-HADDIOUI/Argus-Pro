"""Pydantic data contracts flowing through the bus, agents, and API."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from argus.domain.enums import ClaimStatus, ClaimType, Modality, Specificity
from argus.domain.geohash import encode
from argus.domain.ids import observation_id


class Location(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    geohash: str = ""

    @model_validator(mode="after")
    def _fill_geohash(self) -> Location:
        # A field validator never runs for an omitted field, so deriving the
        # geohash here (after) is the only way every constructed Location
        # carries one — claim identity and sibling lookups depend on it.
        if not self.geohash:
            self.geohash = encode(self.lat, self.lon, 5)
        return self

    def distance_km(self, other: Location) -> float:
        from argus.domain.geohash import haversine_km

        return haversine_km(self.lat, self.lon, other.lat, other.lon)


class RawEvent(BaseModel):
    """Envelope produced by every ingestion connector onto a `raw.*` topic."""

    event_id: str
    source: str  # "usgs", "gdacs", "firms", "openweather", "mastodon", "news_rss", "synthetic"
    modality: Modality
    occurred_at: datetime
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    payload: dict[str, Any]
    source_url: str = ""

    model_config = {"frozen": False}


class Observation(BaseModel):
    """Structured, confidence-scored perception output. Never free text alone."""

    observation_id: str = Field(default_factory=observation_id)
    agent_id: str
    modality: Modality
    claim_type: ClaimType
    location: Location
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str
    raw_evidence_ref: str = ""
    source_url: str = ""
    source_event_id: str = ""
    specificity: Specificity = Specificity.SECONDHAND
    severity: float = Field(default=0.5, ge=0.0, le=1.0)
    extras: dict[str, Any] = Field(default_factory=dict)


class ObservationRef(BaseModel):
    """Lightweight pointer stored on a claim for each supporting observation."""

    observation_id: str
    agent_id: str
    modality: Modality
    confidence: float
    timestamp: datetime
    summary: str = ""
    specificity: Specificity = Specificity.SECONDHAND
    severity: float = 0.5
    source_url: str = ""


class CriticFlag(BaseModel):
    type: str  # "contradiction" | "negation_evidence" | "low_specificity" | "duplicate_burst"
    detail: str
    ref_claim_id: str | None = None
    penalty: float = 0.0


class HumanReview(BaseModel):
    reviewer: str | None = None
    decision: str | None = None  # "confirm" | "reject"
    note: str | None = None
    reviewed_at: datetime | None = None


class PlanItem(BaseModel):
    rank: int
    claim_id: str
    claim_type: ClaimType
    priority_score: float
    rationale: str


class Claim(BaseModel):
    """The central stateful object of ARGUS. Immutable ID, evolving state."""

    claim_id: str
    claim_type: ClaimType
    location: Location
    first_seen: datetime
    last_updated: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: ClaimStatus = ClaimStatus.PENDING
    supporting_observations: list[ObservationRef] = Field(default_factory=list)
    verification_score: float = 0.0
    penalized_score: float | None = None
    verified_at: datetime | None = None
    critic_flags: list[CriticFlag] = Field(default_factory=list)
    human_review: HumanReview | None = None
    modalities: set[Modality] = Field(default_factory=set)
    plan: list[PlanItem] = Field(default_factory=list)
    simulation: dict[str, Any] | None = None
    alerts_sent: list[str] = Field(default_factory=list)

    def merge_observation(self, obs: Observation) -> bool:
        """Add an observation; returns True if it was new (idempotent on replays)."""
        if any(ref.observation_id == obs.observation_id for ref in self.supporting_observations):
            return False
        self.supporting_observations.append(
            ObservationRef(
                observation_id=obs.observation_id,
                agent_id=obs.agent_id,
                modality=obs.modality,
                confidence=obs.confidence,
                timestamp=obs.timestamp,
                summary=obs.summary,
                specificity=obs.specificity,
                severity=obs.severity,
                source_url=obs.source_url,
            )
        )
        self.modalities.add(obs.modality)
        self.last_updated = datetime.now(UTC)
        if obs.timestamp < self.first_seen:
            self.first_seen = obs.timestamp
        # Keep the claim anchored at the highest-severity observation's location
        # drift: recenter only if the new observation is meaningfully far away.
        return True

    @property
    def max_severity(self) -> float:
        if not self.supporting_observations:
            return 0.0
        return max(ref.severity for ref in self.supporting_observations)

    @property
    def best_summary(self) -> str:
        if not self.supporting_observations:
            return ""
        best = max(
            self.supporting_observations,
            key=lambda r: (r.specificity == "eyewitness", r.confidence),
        )
        return best.summary

    def effective_score(self) -> float:
        return self.penalized_score if self.penalized_score is not None else self.verification_score


def utcnow() -> datetime:
    return datetime.now(UTC)


def clamp01(x: float) -> float:
    if math.isnan(x):
        return 0.0
    return max(0.0, min(1.0, x))
