"""Synthetic scenario generator — demo and load-test source, no network.

Encodes a scripted multi-modality crisis scenario (an earthquake with
aftershocks, social reports, official alerts, and weather) so the full
pipeline is demonstrable offline and honestly labelled as synthetic.
"""

from __future__ import annotations

import logging
import random
from datetime import UTC, datetime, timedelta

import httpx

from argus.bus.topics import TOPICS
from argus.domain.enums import ClaimType, Modality
from argus.domain.ids import event_id
from argus.domain.models import RawEvent
from argus.ingestion.base import BaseConnector

logger = logging.getLogger(__name__)

# Al Haouz region, Morocco — same geography as the backtest dataset.
SCENARIO_CENTER = (31.06, -8.42)

_SOCIAL_TEMPLATES = [
    "Strong shaking just hit near Imlil, walls cracked, people in the street #earthquake",
    "I saw dust clouds rising from the mountains south of Marrakesh after the quake",
    "Hearing reports of a building collapse in the old medina — unconfirmed #earthquake",
    "My cousin says the road to Asni is blocked by rockfall, secondhand info",
    "Rumors circulating about a bigger quake coming tomorrow — no official source",
    "Power is out in Asni since the shaking started #earthquake",
]
_NEWS_TEMPLATES = [
    "Magnitude 6.8 earthquake strikes Al Haouz province, Morocco — significant damage reported",
    "Aftershocks continue across the High Atlas region, rescue teams deploying",
    "Authorities report roads blocked between Marrakesh and Imlil",
]


class SyntheticConnector(BaseConnector):
    """Emits a rolling synthetic scenario. Used by `argus demo` and loadtest."""

    source = "synthetic"
    topic = TOPICS.raw_seismic  # primary topic; other events published directly

    def __init__(self, settings, bus, lake, *, rate: float = 5.0) -> None:
        super().__init__(settings, bus, lake)
        self.rate = rate  # events per second
        self._rng = random.Random(42)
        self._t0: datetime | None = None
        self._counter = 0

    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        now = datetime.now(UTC)
        if self._t0 is None:
            self._t0 = now
        n = max(1, int(self.rate * self.settings.ingest.interval_seconds))
        return [
            self._make_event(now - timedelta(seconds=self._rng.uniform(0, 30))) for _ in range(n)
        ]

    def make_batch(self, count: int, at: datetime | None = None) -> list[RawEvent]:
        at = at or datetime.now(UTC)
        return [self._make_event(at) for _ in range(count)]

    def _make_event(self, at: datetime) -> RawEvent:
        self._counter += 1
        kind = self._counter % 6
        jitter = lambda: (self._rng.uniform(-0.15, 0.15), self._rng.uniform(-0.15, 0.15))  # noqa: E731
        dlat, dlon = jitter()
        lat, lon = SCENARIO_CENTER[0] + dlat, SCENARIO_CENTER[1] + dlon
        if kind in (0, 1):  # seismic
            return RawEvent(
                event_id=event_id("synthetic", f"quake,{self._counter}"),
                source="synthetic",
                modality=Modality.SEISMIC,
                occurred_at=at,
                payload={
                    "external_id": f"syn-{self._counter}",
                    "magnitude": round(self._rng.uniform(3.0, 6.9), 1),
                    "depth_km": round(self._rng.uniform(5, 30), 1),
                    "place": "Al Haouz region (synthetic)",
                    "lat": lat,
                    "lon": lon,
                    "status": "reviewed" if kind == 0 else "automatic",
                    "tsunami_flag": 0,
                    "significance": 400,
                },
                source_url="synthetic://scenario",
            )
        if kind == 2:  # social
            return RawEvent(
                event_id=event_id("synthetic", f"post,{self._counter}"),
                source="synthetic",
                modality=Modality.SOCIAL,
                occurred_at=at,
                payload={
                    "text": _SOCIAL_TEMPLATES[self._counter % len(_SOCIAL_TEMPLATES)],
                    "hashtag": "earthquake",
                    "author": f"user{self._counter % 7}",
                    "lat": lat,
                    "lon": lon,
                    "place_name": "High Atlas",
                },
                source_url="synthetic://scenario",
            )
        if kind == 3:  # official alert
            return RawEvent(
                event_id=event_id("synthetic", f"gdacs,{self._counter}"),
                source="synthetic",
                modality=Modality.OFFICIAL,
                occurred_at=at,
                payload={
                    "hazard": ClaimType.EARTHQUAKE.value,
                    "alert_level": "orange",
                    "severity_value": 0.8,
                    "country": "Morocco",
                    "title": "GDACS synthetic: earthquake Al Haouz",
                    "lat": lat,
                    "lon": lon,
                },
                source_url="synthetic://scenario",
            )
        if kind == 4:  # news
            return RawEvent(
                event_id=event_id("synthetic", f"news,{self._counter}"),
                source="synthetic",
                modality=Modality.NEWS,
                occurred_at=at,
                payload={
                    "title": _NEWS_TEMPLATES[self._counter % len(_NEWS_TEMPLATES)],
                    "summary": "Synthetic news item for demo/loadtest.",
                    "outlet": "reuters.com",
                    "link": "synthetic://article",
                },
                source_url="synthetic://scenario",
            )
        # weather
        return RawEvent(
            event_id=event_id("synthetic", f"weather,{self._counter}"),
            source="synthetic",
            modality=Modality.WEATHER,
            occurred_at=at,
            payload={
                "city": "Marrakesh",
                "lat": lat,
                "lon": lon,
                "condition": "Clear",
                "description": "clear sky (synthetic)",
                "temp_c": 28.0,
                "humidity": 30,
                "pressure": 1013,
                "wind_speed_ms": round(self._rng.uniform(1, 8), 1),
                "wind_deg": 220,
                "rain_1h_mm": 0.0,
            },
            source_url="synthetic://scenario",
        )
