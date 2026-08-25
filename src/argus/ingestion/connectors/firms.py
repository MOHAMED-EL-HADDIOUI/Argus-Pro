"""NASA FIRMS active-fire hotspots (VIIRS S-NPP, near-real-time CSV).

Requires a free MAP_KEY (https://firms.modaps.eosdis.nasa.gov/api/area/).
Emits ONE RawEvent per pass containing all hotspots, so the SatelliteAgent
can cluster them statelessly (one pass = one clustering unit).
"""

from __future__ import annotations

import csv
import io
import logging
from datetime import UTC, datetime

import httpx

from argus.bus.topics import TOPICS
from argus.domain.enums import Modality
from argus.domain.ids import event_id
from argus.domain.models import RawEvent
from argus.ingestion.base import BaseConnector

logger = logging.getLogger(__name__)

AREA_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/VIIRS_SNPP_NRT/{area}/{days}"

_CONF_MAP = {"l": 0.5, "n": 0.7, "h": 0.9, "low": 0.5, "nominal": 0.7, "high": 0.9}


class FirmsConnector(BaseConnector):
    source = "firms"
    topic = TOPICS.raw_satellite
    requires_key = True
    key_setting = "firms_map_key"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        url = AREA_URL.format(
            key=self.settings.ingest.firms_map_key,
            area=self.settings.ingest.firms_area,
            days=1,
        )
        resp = await client.get(url)
        resp.raise_for_status()
        return parse_csv(resp.text, "firms")


def _acquired_at(row: dict) -> datetime:
    acq_date = row.get("acq_date", "")
    acq_time = row.get("acq_time", "0000").zfill(4)
    try:
        return datetime.strptime(f"{acq_date} {acq_time}", "%Y-%m-%d %H%M").replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)


def _hotspot(row: dict) -> dict | None:
    """One CSV row -> hotspot record; None when coordinates are unusable."""
    try:
        lat, lon = float(row["latitude"]), float(row["longitude"])
    except (KeyError, ValueError):
        return None
    acquired = _acquired_at(row)
    return {
        "lat": lat,
        "lon": lon,
        "brightness": _f(row.get("bright_ti4")),
        "frp": _f(row.get("frp")),
        "confidence": _CONF_MAP.get(str(row.get("confidence", "n")).lower(), 0.7),
        "daynight": row.get("daynight", ""),
        "satellite": row.get("satellite", ""),
        "acquired": acquired.isoformat(),
    }


def parse_csv(text: str, source: str) -> list[RawEvent]:
    """Parse a VIIRS CSV pass into one RawEvent carrying all hotspots."""
    hotspots: list[dict] = []
    latest: datetime | None = None
    for row in csv.DictReader(io.StringIO(text.strip())):
        hs = _hotspot(row)
        if hs is None:
            continue
        acquired = datetime.fromisoformat(hs["acquired"])
        if latest is None or acquired > latest:
            latest = acquired
        hotspots.append(hs)
    if not hotspots:
        return []
    return [
        RawEvent(
            event_id=event_id(source, f"pass,{latest:%Y-%m-%d},{len(hotspots)}"),
            source=source,
            modality=Modality.SATELLITE,
            occurred_at=latest or datetime.now(UTC),
            payload={"hotspots": hotspots, "area": "configured-area", "count": len(hotspots)},
            source_url="https://firms.modaps.eosdis.nasa.gov/",
        )
    ]


def _f(v: str | None) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None
