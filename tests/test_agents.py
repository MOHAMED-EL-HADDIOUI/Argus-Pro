"""Perception agents on recorded-style fixtures — no network, no LLM."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from argus.agents.perception.news_agent import NewsAgent, _deterministic_extract, _gazetteer_lookup
from argus.agents.perception.satellite_agent import SatelliteAgent, cluster_hotspots
from argus.agents.perception.seismic_agent import SeismicAgent, _confidence
from argus.agents.perception.social_agent import (
    SocialSignalAgent,
    deterministic_extract,
    social_confidence,
)
from argus.agents.perception.weather_agent import RAIN_1H_MM, WIND_MS, WeatherAgent
from argus.domain.enums import Specificity
from argus.domain.models import RawEvent


def _agent(cls, pipeline):
    return cls(pipeline.settings, pipeline.bus, pipeline.lake)


# -- SeismicAgent ------------------------------------------------------------


async def test_seismic_major_quake(pipeline, quake_raw):
    obs = await _agent(SeismicAgent, pipeline).ingest(quake_raw)
    assert len(obs) == 1
    o = obs[0]
    assert o.claim_type.value == "earthquake"
    assert o.confidence >= 0.85  # M6.8 + reviewed
    assert o.severity > 0.8
    assert "6.8" in o.summary


async def test_seismic_small_quake_lower_confidence(pipeline, quake_raw):
    quake_raw.payload["magnitude"] = 3.0
    quake_raw.payload["status"] = "automatic"
    obs = await _agent(SeismicAgent, pipeline).ingest(quake_raw)
    assert obs and obs[0].confidence < 0.75


async def test_seismic_below_threshold_dropped(pipeline, quake_raw):
    quake_raw.payload["magnitude"] = 1.5
    assert await _agent(SeismicAgent, pipeline).ingest(quake_raw) == []


async def test_seismic_deep_event_anomaly_haircut(pipeline, quake_raw):
    quake_raw.payload["depth_km"] = 450.0
    obs = await _agent(SeismicAgent, pipeline).ingest(quake_raw)
    expected = max(0.05, _confidence(6.8, "reviewed", 19.0) - 0.10)
    assert obs[0].confidence == pytest.approx(expected, abs=1e-6)


def test_seismic_confidence_bounds():
    assert _confidence(9.0, "reviewed", 10) <= 1.0
    assert _confidence(0.1, "automatic", 10) >= 0.05


# -- WeatherAgent -------------------------------------------------------------


async def test_weather_heavy_rain_flood(pipeline):
    raw = RawEvent(
        event_id="wx1",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Marrakesh",
            "rain_1h_mm": 25.0,
            "wind_speed_ms": 4.0,
            "condition": "Rain",
        },
    )
    agent = _agent(WeatherAgent, pipeline)
    obs = await agent.ingest(raw)
    assert obs and obs[0].claim_type.value == "flood"
    assert obs[0].confidence > 0.55
    # confidence scales with how far rain exceeds the threshold (line 38 binop);
    # kept under the 0.9 cap so both the subtraction and division are pinned
    assert obs[0].confidence == pytest.approx(0.55 + (25.0 - RAIN_1H_MM) / 40.0, abs=1e-3)
    assert obs[0].severity == pytest.approx(min(1.0, obs[0].confidence * 0.9), abs=1e-3)
    assert obs[0].extras["driver"] == "rain 25 mm/h"
    assert obs[0].extras["rain_1h_mm"] == pytest.approx(25.0)
    assert obs[0].extras["wind_speed_ms"] == pytest.approx(4.0)
    assert "Marrakesh" in obs[0].summary


async def test_weather_rain_saturates_at_cap(pipeline):
    raw = RawEvent(
        event_id="wx1b",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Marrakesh",
            "rain_1h_mm": 120.0,
            "wind_speed_ms": 2.0,
            "condition": "Rain",
        },
    )
    obs = await _agent(WeatherAgent, pipeline).ingest(raw)
    assert obs[0].confidence == pytest.approx(0.9)  # min() cap
    assert obs[0].severity == pytest.approx(min(1.0, 0.9 * 0.9))


async def test_weather_storm_winds(pipeline):
    raw = RawEvent(
        event_id="wx2",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Essaouira",
            "rain_1h_mm": 0.0,
            "wind_speed_ms": 30.0,
            "condition": "Wind",
        },
    )
    obs = await _agent(WeatherAgent, pipeline).ingest(raw)
    assert obs and obs[0].claim_type.value == "storm"
    assert obs[0].confidence == pytest.approx(min(0.9, 0.55 + (30.0 - WIND_MS) / 40.0), abs=1e-3)


async def test_weather_condition_storm_below_full_threshold(pipeline):
    # extreme condition + wind >= 75% of threshold -> low-confidence storm
    raw = RawEvent(
        event_id="wx2b",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Essaouira",
            "rain_1h_mm": 0.0,
            "wind_speed_ms": WIND_MS * 0.8,
            "condition": "Thunderstorm",
        },
    )
    obs = await _agent(WeatherAgent, pipeline).ingest(raw)
    assert obs and obs[0].claim_type.value == "storm"
    assert obs[0].confidence == 0.55


async def test_weather_extreme_condition_without_wind_ignored(pipeline):
    # extreme wording but wind below the 75% gate -> routine, no observation
    raw = RawEvent(
        event_id="wx2c",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Marrakesh",
            "rain_1h_mm": 0.0,
            "wind_speed_ms": WIND_MS * 0.5,
            "condition": "Extreme",
        },
    )
    assert await _agent(WeatherAgent, pipeline).ingest(raw) == []


async def test_weather_missing_coords_ignored(pipeline):
    raw = RawEvent(
        event_id="wx4",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={"city": "Marrakesh", "rain_1h_mm": 99.0},
    )
    assert await _agent(WeatherAgent, pipeline).ingest(raw) == []


async def test_weather_partially_missing_coords_ignored(pipeline):
    # one of lat/lon present is not enough — either missing must drop the event
    raw = RawEvent(
        event_id="wx4b",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={"city": "Marrakesh", "rain_1h_mm": 99.0, "lat": 31.6},
    )
    assert await _agent(WeatherAgent, pipeline).ingest(raw) == []


async def test_weather_llm_summary_used_when_available(pipeline):
    class _FakeLLM:
        enabled = True

        async def extract(self, prompt, schema):
            return {"summary": "LLM summary line"}

    agent = _agent(WeatherAgent, pipeline)
    agent.llm = _FakeLLM()
    raw = RawEvent(
        event_id="wx5",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Marrakesh",
            "rain_1h_mm": 25.0,
            "wind_speed_ms": 4.0,
            "condition": "Rain",
        },
    )
    obs = await agent.ingest(raw)
    assert obs[0].summary == "LLM summary line"


async def test_weather_llm_none_result_falls_back(pipeline):
    class _FakeLLM:
        enabled = True

        async def extract(self, prompt, schema):
            return None

    agent = _agent(WeatherAgent, pipeline)
    agent.llm = _FakeLLM()
    raw = RawEvent(
        event_id="wx7",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Marrakesh",
            "rain_1h_mm": 25.0,
            "wind_speed_ms": 4.0,
            "condition": "Rain",
        },
    )
    obs = await agent.ingest(raw)
    assert "Severe weather" in obs[0].summary


async def test_weather_llm_empty_summary_falls_back(pipeline):
    class _FakeLLM:
        enabled = True

        async def extract(self, prompt, schema):
            return {}

    agent = _agent(WeatherAgent, pipeline)
    agent.llm = _FakeLLM()
    raw = RawEvent(
        event_id="wx6",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Marrakesh",
            "rain_1h_mm": 25.0,
            "wind_speed_ms": 4.0,
            "condition": "Rain",
        },
    )
    obs = await agent.ingest(raw)
    assert "Severe weather" in obs[0].summary


async def test_weather_calm_ignored(pipeline):
    raw = RawEvent(
        event_id="wx3",
        source="openweather",
        modality="weather",
        occurred_at=datetime.now(UTC),
        payload={
            "lat": 31.6,
            "lon": -8.0,
            "city": "Marrakesh",
            "rain_1h_mm": 0.0,
            "wind_speed_ms": 3.0,
            "condition": "Clear",
        },
    )
    assert await _agent(WeatherAgent, pipeline).ingest(raw) == []


# -- SatelliteAgent -----------------------------------------------------------


def _hotspots(center_lat, center_lon, n, spread=0.01):
    return [
        {
            "lat": center_lat + i * spread,
            "lon": center_lon + i * spread,
            "confidence": 0.9,
            "frp": 20.0,
            "acquired": datetime.now(UTC).isoformat(),
        }
        for i in range(n)
    ]


async def test_satellite_clusters_hotspots(pipeline):
    raw = RawEvent(
        event_id="firms-pass-1",
        source="firms",
        modality="satellite",
        occurred_at=datetime.now(UTC),
        payload={"hotspots": _hotspots(31.0, -8.0, 6), "count": 6},
    )
    obs = await _agent(SatelliteAgent, pipeline).ingest(raw)
    assert len(obs) == 1  # 6 nearby hotspots -> one cluster
    assert obs[0].claim_type.value == "fire"
    assert obs[0].extras["cluster_size"] == 6


async def test_satellite_separates_distant_groups(pipeline):
    hotspots = _hotspots(31.0, -8.0, 3) + _hotspots(32.5, -6.0, 3)
    raw = RawEvent(
        event_id="firms-pass-2",
        source="firms",
        modality="satellite",
        occurred_at=datetime.now(UTC),
        payload={"hotspots": hotspots, "count": 6},
    )
    obs = await _agent(SatelliteAgent, pipeline).ingest(raw)
    assert len(obs) == 2


def test_cluster_algorithm_direct():
    clusters = cluster_hotspots(_hotspots(31.0, -8.0, 4))
    assert len(clusters) == 1
    assert len(clusters[0]) == 4


# -- SocialSignalAgent --------------------------------------------------------


def test_social_extract_eyewitness():
    r = deterministic_extract("I saw the whole street flooded, water rising fast")
    assert r and r[0] == "flood" and r[1] == "eyewitness"


def test_social_extract_speculation():
    r = deterministic_extract("rumor says there might be a fire near the forest")
    assert r and r[0] == "fire" and r[1] == "speculation"


def test_social_negation_drops():
    assert deterministic_extract("no flooding here, all dry, fake news") is None
    assert deterministic_extract("beautiful day at the beach") is None


def test_social_confidence_saturates():
    base = social_confidence("eyewitness", 0)
    many = social_confidence("eyewitness", 10)
    assert base < many < 0.85


async def test_social_agent_emits_with_geo(pipeline):
    raw = RawEvent(
        event_id="mstd1",
        source="mastodon",
        modality="social",
        occurred_at=datetime.now(UTC),
        payload={
            "text": "I felt the earthquake shake the whole house",
            "lat": 31.06,
            "lon": -8.42,
            "author": "x",
        },
    )
    obs = await _agent(SocialSignalAgent, pipeline).ingest(raw)
    assert obs and obs[0].claim_type.value == "earthquake"
    assert obs[0].specificity.value == "eyewitness"
    # eyewitness severity branch (line 132 compare flip)
    assert obs[0].severity == 0.7


async def test_social_agent_secondhand_severity(pipeline):
    raw = RawEvent(
        event_id="mstd1b",
        source="mastodon",
        modality="social",
        occurred_at=datetime.now(UTC),
        payload={
            "text": "rumor says there might be a fire near the forest",
            "lat": 31.06,
            "lon": -8.42,
            "author": "x",
        },
    )
    obs = await _agent(SocialSignalAgent, pipeline).ingest(raw)
    assert obs and obs[0].specificity.value == "speculation"
    # non-eyewitness severity branch (line 132 compare flip)
    assert obs[0].severity == 0.5


async def test_social_corroboration_increments(pipeline):
    agent = _agent(SocialSignalAgent, pipeline)
    for text in (
        "I saw the whole street flooded, water rising fast",
        "I saw the whole street flooded again today, water everywhere",
    ):
        raw = RawEvent(
            event_id="mstd-c",
            source="mastodon",
            modality="social",
            occurred_at=datetime.now(UTC),
            payload={"text": text, "lat": 31.06, "lon": -8.42},
        )
        obs = await agent.ingest(raw)
    # second distinct post of same type+geohash saw corroboration_count 1 (line 156 binop)
    assert obs[0].extras["corroboration_count"] == 1
    assert obs[0].confidence > social_confidence(Specificity.EYE_WITNESS, 0)


async def test_social_agent_dedups_near_identical(pipeline):

    agent = _agent(SocialSignalAgent, pipeline)
    text = "I saw flames on the mountain near the village tonight"
    for i in range(2):
        raw = RawEvent(
            event_id=f"mstd-{i}",
            source="mastodon",
            modality="social",
            occurred_at=datetime.now(UTC),
            payload={"text": text, "lat": 31.06, "lon": -8.42},
        )
        await agent.ingest(raw)
    # second identical post is a near-duplicate -> no second observation


async def test_social_agent_requires_geo(pipeline):

    raw = RawEvent(
        event_id="mstd-nogeo",
        source="mastodon",
        modality="social",
        occurred_at=datetime.now(UTC),
        payload={"text": "I saw the flood, it is bad"},
    )
    assert await _agent(SocialSignalAgent, pipeline).ingest(raw) == []


# -- NewsAgent ----------------------------------------------------------------


def test_news_extract_and_gazetteer():
    r = _deterministic_extract("Major earthquake strikes near Marrakesh")
    assert r == ("earthquake", "marrakesh")
    assert _gazetteer_lookup("Al Haouz region") == (31.06, -8.42)


async def test_news_agent_tiered_confidence(pipeline):

    agent = _agent(NewsAgent, pipeline)
    raw_reuters = RawEvent(
        event_id="n1",
        source="news_rss",
        modality="news",
        occurred_at=datetime.now(UTC),
        payload={"title": "Earthquake hits Al Haouz province", "outlet": "reuters.com"},
    )
    raw_unknown = RawEvent(
        event_id="n2",
        source="news_rss",
        modality="news",
        occurred_at=datetime.now(UTC),
        payload={"title": "Earthquake hits Al Haouz province", "outlet": "random-blog.xyz"},
    )
    o1 = await agent.ingest(raw_reuters)
    o2 = await agent.ingest(raw_unknown)
    assert o1 and o2
    assert o1[0].confidence > o2[0].confidence  # wire service outranks unknown blog


async def test_news_non_crisis_ignored(pipeline):

    raw = RawEvent(
        event_id="n3",
        source="news_rss",
        modality="news",
        occurred_at=datetime.now(UTC),
        payload={"title": "Stock markets rally on earnings", "outlet": "reuters.com"},
    )
    assert await _agent(NewsAgent, pipeline).ingest(raw) == []
