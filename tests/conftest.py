"""Shared fixtures — everything offline: in-memory bus, temp SQLite, no network."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from argus.bus.memory import InMemoryEventBus  # noqa: E402
from argus.config import Settings  # noqa: E402
from argus.domain.models import Location, Observation, RawEvent  # noqa: E402
from argus.lake.writer import ParquetLake  # noqa: E402
from argus.pipeline import Pipeline  # noqa: E402


def make_settings(tmp_path: Path) -> Settings:
    s = Settings()
    s.data_dir = tmp_path / "data"
    s.store.url = f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}"
    s.lake.url = str(tmp_path / "lake")
    s.ingest.interval_seconds = 0.2
    return s


@pytest.fixture
def settings(tmp_path) -> Settings:
    s = make_settings(tmp_path)
    s.api.allow_open_writes = True  # API tests exercise write endpoints like a dev deployment
    return s


@pytest.fixture
def bus() -> InMemoryEventBus:
    return InMemoryEventBus()


@pytest.fixture
def lake(settings, tmp_path) -> ParquetLake:
    return ParquetLake(settings)


@pytest.fixture
async def pipeline(settings, tmp_path) -> Pipeline:
    p = Pipeline(settings)
    await p.setup()
    yield p
    await p.close()


@pytest.fixture
def quake_raw() -> RawEvent:
    return RawEvent(
        event_id="usgs-test-1",
        source="usgs",
        modality="seismic",
        occurred_at=datetime(2023, 9, 8, 22, 11, tzinfo=UTC),
        payload={
            "external_id": "us7000kufc",
            "magnitude": 6.8,
            "depth_km": 19.0,
            "place": "Al Haouz, Morocco",
            "lat": 31.06,
            "lon": -8.42,
            "status": "reviewed",
            "tsunami_flag": 0,
            "significance": 800,
        },
        source_url="https://earthquake.usgs.gov/",
    )


def make_obs(
    agent_id: str,
    modality: str,
    claim_type: str,
    lat: float = 31.06,
    lon: float = -8.42,
    confidence: float = 0.8,
    summary: str = "test observation",
    at: datetime | None = None,
    specificity: str = "secondhand",
    severity: float = 0.6,
) -> Observation:
    return Observation(
        agent_id=agent_id,
        modality=modality,  # type: ignore[arg-type]
        claim_type=claim_type,  # type: ignore[arg-type]
        location=Location(lat=lat, lon=lon),
        timestamp=at or datetime.now(UTC),
        confidence=confidence,
        summary=summary,
        specificity=specificity,  # type: ignore[arg-type]
        severity=severity,
    )
