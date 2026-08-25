"""Deterministic claim IDs: same event -> same claim, different bucket -> not."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from argus.domain.ids import claim_id, event_id, time_bucket


def test_same_event_same_id():
    t = datetime(2023, 9, 8, 22, 11, tzinfo=UTC)
    a = claim_id("earthquake", "swek8", t)
    b = claim_id("earthquake", "swek8", t + timedelta(minutes=3))
    assert a == b  # same 15-minute bucket


def test_bucket_boundary_splits():
    t = datetime(2023, 9, 8, 22, 11, tzinfo=UTC)
    a = claim_id("earthquake", "swek8", t)
    b = claim_id("earthquake", "swek8", t + timedelta(minutes=16))
    assert a != b


def test_different_type_or_place_differ():
    t = datetime(2023, 9, 8, 22, 11, tzinfo=UTC)
    assert claim_id("earthquake", "swek8", t) != claim_id("flood", "swek8", t)
    assert claim_id("earthquake", "swek8", t) != claim_id("earthquake", "swek9", t)


def test_event_id_stable():
    assert event_id("usgs", "abc123") == event_id("usgs", "abc123")
    assert event_id("usgs", "abc123") != event_id("usgs", "abc124")


def test_time_bucket_values():
    epoch = datetime(1970, 1, 1, 0, 7, tzinfo=UTC)
    assert time_bucket(epoch) == 0
    assert time_bucket(epoch + timedelta(minutes=15)) == 1
