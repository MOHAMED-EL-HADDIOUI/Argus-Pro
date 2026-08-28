"""Connector registry: build every configured connector for a pipeline."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from argus.ingestion.base import BaseConnector
from argus.ingestion.connectors.firms import FirmsConnector
from argus.ingestion.connectors.gdacs import GdacsConnector
from argus.ingestion.connectors.mastodon import MastodonConnector
from argus.ingestion.connectors.news_rss import NewsRssConnector
from argus.ingestion.connectors.openweather import OpenWeatherConnector
from argus.ingestion.connectors.usgs import UsgsConnector

if TYPE_CHECKING:
    from argus.bus.base import EventBus
    from argus.config import Settings
    from argus.lake.writer import ParquetLake

logger = logging.getLogger(__name__)

ALL_CONNECTORS: list[type[BaseConnector]] = [
    UsgsConnector,
    GdacsConnector,
    FirmsConnector,
    OpenWeatherConnector,
    MastodonConnector,
    NewsRssConnector,
]


def build_connectors(settings: Settings, bus: EventBus, lake: ParquetLake) -> list[BaseConnector]:
    enabled: list[BaseConnector] = []
    allowed = set(settings.ingest.live_sources_list)
    if allowed:
        known = {cls.source for cls in ALL_CONNECTORS}
        unknown = sorted(allowed - known)
        if unknown:
            logger.warning(
                "unknown live source(s) ignored: %s (known: %s)",
                ", ".join(unknown),
                ", ".join(sorted(known)),
            )
    for cls in ALL_CONNECTORS:
        if allowed and cls.source not in allowed:
            continue
        if not cls.is_configured(settings.ingest):
            logger.warning("connector %s skipped (missing API key)", cls.source)
            continue
        enabled.append(cls(settings, bus, lake))
    return enabled
