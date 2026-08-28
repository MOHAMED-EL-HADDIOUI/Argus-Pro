"""Parquet lake: partitioned writes, appends, replay reads — all local."""

from __future__ import annotations

from datetime import UTC, datetime


def today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


async def test_write_and_read_roundtrip(lake):
    ref = lake.write(
        "raw_seismic", [{"event_id": "e1", "mag": 5.1}, {"event_id": "e2", "mag": 4.3}]
    )
    assert ref.startswith("lake://raw_seismic/year=")
    records = lake.read_topic_day("raw_seismic", today())
    assert sorted(r["event_id"] for r in records) == ["e1", "e2"]


async def test_same_hour_append_concatenates(lake):
    lake.write("raw_social", [{"event_id": "s1"}])
    lake.write("raw_social", [{"event_id": "s2"}, {"event_id": "s3"}])
    records = lake.read_topic_day("raw_social", today())
    assert len(records) == 3


async def test_empty_write_is_noop(lake):
    assert lake.write("raw_news", []) == ""
    assert lake.read_topic_day("raw_news", today()) == []


async def test_missing_day_returns_empty(lake):
    lake.write("raw_official", [{"event_id": "o1"}])
    assert lake.read_topic_day("raw_official", "1999-01-01") == []


async def test_topics_are_isolated(lake):
    lake.write("topic_a", [{"v": 1}])
    lake.write("topic_b", [{"v": 2}])
    a = lake.read_topic_day("topic_a", today())
    b = lake.read_topic_day("topic_b", today())
    assert [r["v"] for r in a] == [1] and [r["v"] for r in b] == [2]
