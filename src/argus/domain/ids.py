"""Deterministic identifier helpers.

The claim ID is a hash of (claim_type, geohash, time bucket). Repeated
observations of the same real-world event therefore merge into one claim
instead of spawning duplicates — replay-safe and idempotent by construction.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta

# Claims bucket time into 15-minute windows.
CLAIM_TIME_BUCKET = timedelta(minutes=15)


def time_bucket(ts: datetime, bucket: timedelta = CLAIM_TIME_BUCKET) -> int:
    """Epoch-seconds index of the bucket containing ``ts``."""
    epoch = int(ts.timestamp())
    size = int(bucket.total_seconds())
    return epoch // size


def claim_id(claim_type: str, geohash: str, ts: datetime) -> str:
    """Stable claim identity for a (type, place, time-window) triple."""
    raw = f"{claim_type}|{geohash}|{time_bucket(ts)}".encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def observation_id() -> str:
    return uuid.uuid4().hex


def event_id(source: str, external_key: str) -> str:
    """Stable idempotency key for an ingested raw event."""
    raw = f"{source}|{external_key}".encode()
    return hashlib.sha256(raw).hexdigest()[:24]
