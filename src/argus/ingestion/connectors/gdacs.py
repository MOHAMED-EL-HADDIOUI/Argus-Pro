"""GDACS global disaster alerts — official multi-hazard feed, no key.

Parses the GDACS RSS feed for floods, cyclones, earthquakes, and wildfires.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import feedparser
import httpx

from argus.bus.topics import TOPICS
from argus.domain.enums import ClaimType, Modality
from argus.domain.ids import event_id
from argus.domain.models import RawEvent
from argus.ingestion.base import BaseConnector

logger = logging.getLogger(__name__)

FEED_URL = "https://www.gdacs.org/xml/rss.xml"

_HAZARD_MAP = {
    "earthquake": ClaimType.EARTHQUAKE,
    "flood": ClaimType.FLOOD,
    "cyclone": ClaimType.STORM,
    "wildfire": ClaimType.FIRE,
}

_COORD_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)")


class GdacsConnector(BaseConnector):
    source = "gdacs"
    topic = TOPICS.raw_official

    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        resp = await client.get(FEED_URL)
        resp.raise_for_status()
        return parse_feed(resp.text, "gdacs")


def _entry_hazard(title: str) -> str:
    low = title.lower()
    for key in _HAZARD_MAP:
        if key in low:
            return key
    return "other"


def _entry_coords(entry) -> tuple[float, float] | None:
    lat = getattr(entry, "gdacs_latitude", None)
    lon = getattr(entry, "gdacs_longitude", None)
    if lat is None or lon is None:
        text = getattr(entry, "gdacs_coordinates", "") or getattr(entry, "point", "") or ""
        m = _COORD_RE.search(text)
        if m:
            return float(m.group(1)), float(m.group(2))
        return None
    return float(lat), float(lon)


def _entry_time(entry) -> datetime:
    published = getattr(entry, "published", None)
    if not published:
        return datetime.now(UTC)
    try:
        return parsedate_to_datetime(published).astimezone(UTC)
    except (TypeError, ValueError):
        return datetime.now(UTC)


def _entry_to_event(source: str, entry) -> RawEvent | None:
    title = getattr(entry, "title", "") or ""
    alert_level = (getattr(entry, "gdacs_alertlevel", "") or "").lower()
    if alert_level in ("", "green"):
        # Green = informational; keep only orange/red alerts as signals.
        return None
    coords = _entry_coords(entry)
    if coords is None:
        return None
    lat, lon = coords
    hazard = _entry_hazard(title)
    external = getattr(entry, "gdacs_eventid", None) or entry.get("id", title)
    return RawEvent(
        event_id=event_id(source, external),
        source=source,
        modality=Modality.OFFICIAL,
        occurred_at=_entry_time(entry),
        payload={
            "hazard": _HAZARD_MAP.get(hazard, ClaimType.OTHER).value,
            "alert_level": alert_level,
            "severity_value": getattr(entry, "gdacs_severity", 0.5) or 0.5,
            "country": getattr(entry, "gdacs_country", "") or "",
            "title": title,
            "lat": float(lat),
            "lon": float(lon),
        },
        source_url=getattr(entry, "link", "https://www.gdacs.org/"),
    )


def parse_feed(xml_text: str, source: str) -> list[RawEvent]:
    parsed = feedparser.parse(xml_text)
    events: list[RawEvent] = []
    for entry in parsed.entries:
        ev = _entry_to_event(source, entry)
        if ev is not None:
            events.append(ev)
    return events
