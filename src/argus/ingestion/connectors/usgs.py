"""USGS earthquake feed — no API key, generous limits.

Live: 1-day M2.5+ summary feed. Backfill: FDSN event query (used by the
dataset builder for historical events).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx

from argus.bus.topics import TOPICS
from argus.domain.enums import Modality
from argus.domain.ids import event_id
from argus.domain.models import RawEvent
from argus.ingestion.base import BaseConnector

logger = logging.getLogger(__name__)

LIVE_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
FDSN_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"


class UsgsConnector(BaseConnector):
    source = "usgs"
    topic = TOPICS.raw_seismic

    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        resp = await client.get(LIVE_URL)
        resp.raise_for_status()
        return parse_geojson(resp.json(), "usgs")


def _seismic_payload(
    props: dict, lat: float, lon: float, depth_km: float | None, external_key: str
) -> dict:
    return {
        "external_id": external_key,
        "magnitude": props.get("mag"),
        "depth_km": depth_km,
        "place": props.get("place") or "",
        "lat": lat,
        "lon": lon,
        "tsunami_flag": props.get("tsunami") or 0,
        "status": props.get("status") or "automatic",
        "mag_type": props.get("magType") or "",
        "significance": props.get("sig") or 0,
    }


def _feature_geo(feature: dict) -> tuple[dict, tuple]:
    """(properties, coordinates-triple) tolerating missing geometry."""
    props = feature.get("properties") or {}
    coords = (feature.get("geometry") or {}).get("coordinates") or [None, None, None]
    return props, coords


def _external_key(props: dict, feature: dict, lat, lon, ts_ms) -> str:
    return str(props.get("code") or feature.get("id") or f"{lat},{lon},{ts_ms}")


def _feature_to_event(feature: dict, source: str) -> RawEvent | None:
    """One GeoJSON feature -> RawEvent; None when it lacks usable geo/time."""
    props, coords = _feature_geo(feature)
    lon, lat, depth_km = coords[0], coords[1], coords[2]
    if lat is None or lon is None:
        return None
    ts_ms = props.get("time")
    if ts_ms is None:
        return None
    key = _external_key(props, feature, lat, lon, ts_ms)
    return RawEvent(
        event_id=event_id(source, key),
        source=source,
        modality=Modality.SEISMIC,
        occurred_at=datetime.fromtimestamp(ts_ms / 1000, tz=UTC),
        payload=_seismic_payload(props, lat, lon, depth_km, key),
        source_url=props.get("url") or "https://earthquake.usgs.gov/",
    )


def parse_geojson(data: dict, source: str) -> list[RawEvent]:
    """Shared parser for USGS GeoJSON (live feed + FDSN geojson output)."""
    events: list[RawEvent] = []
    for feature in data.get("features", []):
        ev = _feature_to_event(feature, source)
        if ev is not None:
            events.append(ev)
    return events


async def fetch_fdsn_history(
    client: httpx.AsyncClient,
    start: datetime,
    end: datetime,
    min_magnitude: float = 4.0,
    bbox: tuple[float, float, float, float] | None = None,
) -> list[RawEvent]:
    """Historical catalog query — the dataset builder uses this to assemble
    reproducible backtest fixtures from the real USGS archive."""
    params: dict[str, str | float] = {
        "format": "geojson",
        "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
        "endtime": end.strftime("%Y-%m-%dT%H:%M:%S"),
        "minmagnitude": min_magnitude,
        "orderby": "time",
    }
    if bbox:
        params.update(
            {
                "minlatitude": bbox[0],
                "maxlatitude": bbox[1],
                "minlongitude": bbox[2],
                "maxlongitude": bbox[3],
            }
        )
    resp = await client.get(FDSN_URL, params=params)
    resp.raise_for_status()
    return parse_geojson(resp.json(), "usgs_archive")
