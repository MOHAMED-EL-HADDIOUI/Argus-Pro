"""Mastodon public hashtag timelines — no auth needed for public data.

Searches configured hashtags and emits posts with any geo metadata present.
The SocialSignalAgent does the crisis extraction.

Resilience chain per hashtag: configured instances are tried in order
(``ARGUS_INGEST_MASTODON_INSTANCES``) and a 429 rate limit on one falls
through to the next; if every instance rate-limits and the optional
``ARGUS_INGEST_MASTODON_RSS_URL`` bridge template is set, the hashtag is
fetched through that RSS bridge instead. Bridge entries carry no geo
metadata, so they only yield observations when the agent can geocode text.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import feedparser
import httpx

from argus.bus.topics import TOPICS
from argus.domain.enums import Modality
from argus.domain.ids import event_id
from argus.domain.models import RawEvent
from argus.ingestion.base import BaseConnector

logger = logging.getLogger(__name__)

TIMELINE_URL = "https://{instance}/api/v1/timelines/tag/{tag}"


class MastodonConnector(BaseConnector):
    source = "mastodon"
    topic = TOPICS.raw_social

    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        events: list[RawEvent] = []
        for tag in self.settings.ingest.hashtags:
            events.extend(await self._fetch_tag(client, tag))
        return events

    async def _fetch_tag(self, client: httpx.AsyncClient, tag: str) -> list[RawEvent]:
        instances = self.settings.ingest.mastodon_instances_list or ["mastodon.social"]
        rate_limited = 0
        for base in instances:
            try:
                resp = await client.get(
                    TIMELINE_URL.format(instance=base, tag=tag), params={"limit": 40}
                )
            except httpx.HTTPError as exc:
                logger.warning("[mastodon] %s tag=%s network error: %s", base, tag, exc)
                continue
            if resp.status_code == 200:
                return parse_statuses(resp.json(), "mastodon", tag)
            if resp.status_code == 429:
                rate_limited += 1
                logger.warning("[mastodon] %s tag=%s rate-limited (429)", base, tag)
                continue
            # hard error on this instance; other instances won't help with 4xx/5xx
            logger.warning("[mastodon] %s tag=%s -> HTTP %d", base, tag, resp.status_code)
            return []
        if rate_limited:
            return await self._fetch_tag_rss(client, tag)
        return []

    async def _fetch_tag_rss(self, client: httpx.AsyncClient, tag: str) -> list[RawEvent]:
        template = self.settings.ingest.mastodon_rss_url
        if not template:
            logger.warning("[mastodon] tag=%s: all instances rate-limited, no RSS bridge set", tag)
            return []
        url = template.format(tag=tag)
        try:
            resp = await client.get(url)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("[mastodon] RSS bridge %s failed: %s", url, exc)
            return []
        events = parse_rss(resp.text, "mastodon", tag)
        logger.info(
            "[mastodon] tag=%s served by RSS bridge after 429s (%d events)", tag, len(events)
        )
        return events


def _status_to_event(st: dict, source: str, tag: str) -> RawEvent | None:
    text = _strip_html(st.get("content", "") or "")
    if not text:
        return None
    created = st.get("created_at")
    try:
        occurred = (
            datetime.fromisoformat(created.replace("Z", "+00:00")) if created else datetime.now(UTC)
        )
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


def _rss_entry_to_event(entry: dict, source: str, tag: str) -> RawEvent | None:
    text = _strip_html(getattr(entry, "summary", "") or getattr(entry, "title", "") or "")
    if not text:
        return None
    published = getattr(entry, "published", None)
    try:
        occurred = (
            parsedate_to_datetime(published).astimezone(UTC) if published else datetime.now(UTC)
        )
    except (TypeError, ValueError):
        occurred = datetime.now(UTC)
    return RawEvent(
        event_id=event_id(source, entry.get("id") or getattr(entry, "link", "") or text[:64]),
        source=source,
        modality=Modality.SOCIAL,
        occurred_at=occurred,
        payload={
            "text": text,
            "hashtag": tag,
            "author": getattr(entry, "author", ""),
            "lat": None,
            "lon": None,
            "place_name": "",
        },
        source_url=getattr(entry, "link", ""),
    )


def parse_rss(xml_text: str, source: str, tag: str) -> list[RawEvent]:
    """Parse an RSS-bridge feed (RSS-Bridge / nitter style) into social events.

    Last-resort fallback when every Mastodon instance rate-limits. Bridge
    entries carry no geo metadata (lat/lon are None), so downstream the
    SocialSignalAgent only turns them into observations when it can geocode
    the text itself.
    """
    parsed = feedparser.parse(xml_text)
    events: list[RawEvent] = []
    for entry in parsed.entries:
        ev = _rss_entry_to_event(entry, source, tag)
        if ev is not None:
            events.append(ev)
    return events


def _strip_html(html: str) -> str:
    import re

    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    return text.strip()
