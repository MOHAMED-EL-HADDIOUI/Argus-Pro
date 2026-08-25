"""Mastodon public hashtag timelines — no auth needed for public data.

Searches configured hashtags on mastodon.social and emits posts with any
geo metadata present. The SocialSignalAgent does the crisis extraction.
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

TIMELINE_URL = "https://mastodon.social/api/v1/timelines/tag/{tag}"


class MastodonConnector(BaseConnector):
    source = "mastodon"
    topic = TOPICS.raw_social

    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        events: list[RawEvent] = []
        for tag in self.settings.ingest.hashtags:
            resp = await client.get(TIMELINE_URL.format(tag=tag), params={"limit": 40})
            if resp.status_code != 200:
                logger.warning("[mastodon] tag=%s -> HTTP %d", tag, resp.status_code)
                continue
            events.extend(parse_statuses(resp.json(), "mastodon", tag))
        return events


def _status_to_event(st: dict, source: str, tag: str) -> RawEvent | None:
    text = _strip_html(st.get("content", "") or "")
    if not text:
        return None
    created = st.get("created_at")
    try:
        occurred = datetime.fromisoformat(created.replace("Z", "+00:00")) if created else datetime.now(UTC)
    except ValueError:
        occurred = datetime.now(UTC)
    place = st.get("place") or {}
    return RawEvent(
        event_id=event_id(source, st.get("id", text[:64])),
        source=source,
        modality=Modality.SOCIAL,
        occurred_at=occurred,
        payload={
            "text": text,
            "hashtag": tag,
            "author": (st.get("account") or {}).get("acct", ""),
            "language": st.get("language"),
            "lat": place.get("latitude"),
            "lon": place.get("longitude"),
            "place_name": place.get("name", ""),
        },
        source_url=st.get("url", "https://mastodon.social/"),
    )


def parse_statuses(statuses: list[dict], source: str, tag: str) -> list[RawEvent]:
    events: list[RawEvent] = []
    for st in statuses:
        ev = _status_to_event(st, source, tag)
        if ev is not None:
            events.append(ev)
    return events


def _strip_html(html: str) -> str:
    import re

    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    return text.strip()
