"""Core enumerations shared across every layer."""

from __future__ import annotations

from enum import StrEnum


class Modality(StrEnum):
    """Independent sensing channel. Verification requires >= 2 distinct values."""

    SEISMIC = "seismic"
    WEATHER = "weather"
    SATELLITE = "satellite"
    SOCIAL = "social"
    NEWS = "news"
    OFFICIAL = "official"


class ClaimType(StrEnum):
    EARTHQUAKE = "earthquake"
    FLOOD = "flood"
    FIRE = "fire"
    STORM = "storm"
    OTHER = "other"


class ClaimStatus(StrEnum):
    PENDING = "pending"  # awaiting corroboration or review
    VERIFIED = "verified"  # consensus + critic passed
    REJECTED = "rejected"  # failed verification / expired
    ESCALATED = "escalated"  # borderline or contradicted -> human review


class Specificity(StrEnum):
    """How direct the evidence in a social/news observation is."""

    EYE_WITNESS = "eyewitness"
    SECONDHAND = "secondhand"
    SPECULATION = "speculation"
