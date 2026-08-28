"""News RSS ingestion (curated allowlist of outlets — see docs/adrs/0009)."""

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


class NewsRssConnector(BaseConnector):
    source = "news_rss"
    topic = TOPICS.raw_news

    async def fetch(self, client: httpx.AsyncClient) -> list[RawEvent]:
        events: list[RawEvent] = []
        feeds = self.settings.ingest.feeds
        failures: list[httpx.HTTPError] = []
        for feed_url in feeds:
            try:
                resp = await client.get(feed_url)
                resp.raise_for_status()
                events.extend(parse_feed(resp.text, "news_rss", feed_url))
            except httpx.HTTPError as exc:
                # one dead feed must not kill the rest; total outage still
                # raises so retry/backoff + circuit breaker can act on it
                logger.warning("[news_rss] %s failed: %s", feed_url, exc)
                failures.append(exc)
        if feeds and len(failures) == len(feeds):
            raise failures[-1]
        return events


def parse_feed(xml_text: str, source: str, feed_url: str) -> list[RawEvent]:
    parsed = feedparser.parse(xml_text)
    events: list[RawEvent] = []
    for entry in parsed.entries:
        title = getattr(entry, "title", "") or ""
        summary = getattr(entry, "summary", "") or ""
        if not title:
            continue
        published = getattr(entry, "published", None)
        try:
            occurred = (
                parsedate_to_datetime(published).astimezone(UTC) if published else datetime.now(UTC)
            )
        except (TypeError, ValueError):
            occurred = datetime.now(UTC)
        events.append(
            RawEvent(
                event_id=event_id(source, entry.get("id", title)),
                source=source,
                modality=Modality.NEWS,
                occurred_at=occurred,
                payload={
                    "title": title,
                    "summary": summary[:2000],
                    "outlet": _outlet_from_url(feed_url),
                    "link": getattr(entry, "link", ""),
                },
                source_url=getattr(entry, "link", feed_url),
            )
        )
    return events


def _outlet_from_url(feed_url: str) -> str:
    try:
        host = httpx.URL(feed_url).host or "unknown"
    except Exception:
        host = "unknown"
    return host.removeprefix("www.")
