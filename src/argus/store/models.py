"""ORM models. JSON columns keep flexible agent payloads; relational columns
carry everything the API filters on."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class ClaimRow(Base):
    __tablename__ = "claims"
    __table_args__ = (
        # Composite indexes matching the API's dominant query shapes:
        # status/type filters ordered by recency, and bbox prefilter lookups.
        Index("ix_claims_status_updated", "status", "last_updated"),
        Index("ix_claims_type_geohash", "claim_type", "geohash"),
    )

    claim_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    claim_type: Mapped[str] = mapped_column(String(20), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    geohash: Mapped[str] = mapped_column(String(12), index=True)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(12), index=True)
    verification_score: Mapped[float] = mapped_column(Float, default=0.0)
    penalized_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    modalities: Mapped[list] = mapped_column(JSONVariant, default=list)
    supporting_observations: Mapped[list] = mapped_column(JSONVariant, default=list)
    critic_flags: Mapped[list] = mapped_column(JSONVariant, default=list)
    human_review: Mapped[dict | None] = mapped_column(JSONVariant, nullable=True)
    plan: Mapped[list] = mapped_column(JSONVariant, default=list)
    simulation: Mapped[dict | None] = mapped_column(JSONVariant, nullable=True)
    alerts_sent: Mapped[list] = mapped_column(JSONVariant, default=list)


class ObservationRow(Base):
    __tablename__ = "observations"
    __table_args__ = (
        # Sibling lookups (critic + anchoring) filter type+geohash by time window.
        Index("ix_obs_type_geohash_time", "claim_type", "geohash", "timestamp"),
    )

    observation_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    claim_id: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True)
    modality: Mapped[str] = mapped_column(String(16), index=True)
    claim_type: Mapped[str] = mapped_column(String(20), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    geohash: Mapped[str] = mapped_column(String(12), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    severity: Mapped[float] = mapped_column(Float, default=0.5)
    specificity: Mapped[str] = mapped_column(String(16), default="secondhand")
    summary: Mapped[str] = mapped_column(String(1024))
    raw_evidence_ref: Mapped[str] = mapped_column(String(512), default="")
    source_url: Mapped[str] = mapped_column(String(512), default="")
    source_event_id: Mapped[str] = mapped_column(String(64), default="")
    extras: Mapped[dict] = mapped_column(JSONVariant, default=dict)


class TrustScoreRow(Base):
    __tablename__ = "trust_scores"

    agent_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    claim_type: Mapped[str] = mapped_column(String(20), primary_key=True)
    weight: Mapped[float] = mapped_column(Float, default=0.65)
    updates: Mapped[int] = mapped_column(Integer, default=0)
    last_outcome: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WebhookRow(Base):
    __tablename__ = "webhooks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(String(512))
    channel: Mapped[str] = mapped_column(String(16), default="webhook")  # webhook | slack
    regions: Mapped[list] = mapped_column(JSONVariant, default=list)  # geohash prefixes
    claim_types: Mapped[list] = mapped_column(JSONVariant, default=list)
    min_severity: Mapped[float] = mapped_column(Float, default=0.5)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AlertLogRow(Base):
    __tablename__ = "alert_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(16), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    target: Mapped[str] = mapped_column(String(512))
    payload: Mapped[dict] = mapped_column(JSONVariant, default=dict)
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str] = mapped_column(String(512), default="")
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TraceSpanRow(Base):
    """Agent-trace log: every decision on a claim, queryable per claim_id —
    this is what powers the public evidence trail."""

    __tablename__ = "trace_spans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str | None] = mapped_column(String(16), index=True, nullable=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True)
    stage: Mapped[str] = mapped_column(String(32))  # perceive | verify | critic | plan | alert
    detail: Mapped[dict] = mapped_column(JSONVariant, default=dict)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PipelineRunRow(Base):
    __tablename__ = "pipeline_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16))  # live | backtest | loadtest
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meta: Mapped[dict] = mapped_column(JSONVariant, default=dict)


Index("ix_claims_status_time", ClaimRow.status, ClaimRow.last_updated)
