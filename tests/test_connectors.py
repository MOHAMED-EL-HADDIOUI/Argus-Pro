"""Connector parsers on recorded fixtures — zero network."""

from __future__ import annotations

import httpx
import pytest

from argus.ingestion.connectors import build_connectors
from argus.ingestion.connectors.firms import parse_csv as parse_firms
from argus.ingestion.connectors.gdacs import parse_feed as parse_gdacs
from argus.ingestion.connectors.mastodon import MastodonConnector
from argus.ingestion.connectors.mastodon import parse_statuses as parse_mastodon
from argus.ingestion.connectors.news_rss import NewsRssConnector
from argus.ingestion.connectors.news_rss import parse_feed as parse_news
from argus.ingestion.connectors.openweather import parse_current
from argus.ingestion.connectors.usgs import parse_geojson as parse_usgs

USGS_GEOJSON = """
{"type":"FeatureCollection","features":[
  {"type":"Feature","id":"us7000kufc",
   "properties":{"mag":6.8,"place":"Al Haouz, Morocco","time":1694211060000,
                 "updated":1694300000000,"tz":null,"url":"https://earthquake.usgs.gov/earthquakes/eventpage/us7000kufc",
                 "detail":"x","felt":100,"cdi":5,"mmi":6,"alert":"orange","status":"reviewed",
                 "tsunami":0,"sig":800,"net":"us","code":"us7000kufc","magType":"mww","type":"earthquake"},
   "geometry":{"type":"Point","coordinates":[-8.42,31.06,19.0]}}]}
"""

FIRMS_CSV = """latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight
31.05,-8.40,350.2,1.2,1.0,2023-09-08,2211,VIIRS_SNPP_NRT,h,2.0NRT,300.1,25.5,N
31.06,-8.41,340.0,1.3,1.1,2023-09-08,2211,VIIRS_SNPP_NRT,l,2.0NRT,290.0,10.0,N
bad_row_here
"""

GDACS_XML = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>GDACS</title>
<item>
  <title>Orange earthquake alert Morocco M 6.8</title>
  <link>https://www.gdacs.org/report.aspx?eventid=1</link>
  <pubDate>Fri, 08 Sep 2023 22:30:00 GMT</pubDate>
  <gdacs:eventid xmlns:gdacs="http://www.gdacs.org">1</gdacs:eventid>
  <gdacs:alertlevel xmlns:gdacs="http://www.gdacs.org">ORANGE</gdacs:alertlevel>
  <gdacs:latitude xmlns:gdacs="http://www.gdacs.org">31.06</gdacs:latitude>
  <gdacs:longitude xmlns:gdacs="http://www.gdacs.org">-8.42</gdacs:longitude>
  <gdacs:country xmlns:gdacs="http://www.gdacs.org">Morocco</gdacs:country>
</item>
<item>
  <title>Green earthquake alert somewhere M 3.1</title>
  <gdacs:alertlevel xmlns:gdacs="http://www.gdacs.org">GREEN</gdacs:alertlevel>
</item>
</channel></rss>
"""

MASTODON_STATUSES = [
    {
        "id": "111",
        "content": "<p>I felt the <b>earthquake</b> in Marrakesh — strong!</p>",
        "created_at": "2023-09-08T22:15:00.000Z",
        "url": "https://mastodon.social/@x/111",
        "language": "en",
        "account": {"acct": "x@mastodon.social"},
        "place": {"name": "Marrakesh", "latitude": 31.63, "longitude": -7.99},
    }
]

NEWS_XML = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>BBC World</title>
<item>
  <title>Earthquake strikes Morocco's High Atlas region</title>
  <link>https://www.bbc.co.uk/news/world-africa-1</link>
  <guid>bbc-1</guid>
  <pubDate>Fri, 08 Sep 2023 23:00:00 GMT</pubDate>
  <description>Significant damage reported.</description>
</item>
</channel></rss>
"""

OWM_JSON = {
    "id": 2542997,
    "coord": {"lat": 31.63, "lon": -7.99},
    "weather": [{"main": "Rain", "description": "heavy intensity rain"}],
    "main": {"temp": 18.0, "humidity": 90, "pressure": 1010},
    "wind": {"speed": 9.0, "deg": 240},
    "rain": {"1h": 26.0},
    "dt": 1694211060,
    "name": "Marrakesh",
}


def test_usgs_parse():
    events = parse_usgs(__import__("json").loads(USGS_GEOJSON), "usgs")
    assert len(events) == 1
    ev = events[0]
    assert ev.modality.value == "seismic"
    assert ev.payload["magnitude"] == 6.8
    assert ev.payload["lat"] == 31.06
    assert ev.occurred_at.year == 2023


def test_firms_parse():
    events = parse_firms(FIRMS_CSV, "firms")
    assert len(events) == 1  # one pass event with 2 hotspots
    hotspots = events[0].payload["hotspots"]
    assert len(hotspots) == 2
    assert hotspots[0]["confidence"] == 0.9
    assert hotspots[1]["confidence"] == 0.5


def test_gdacs_parse_skips_green():
    events = parse_gdacs(GDACS_XML, "gdacs")
    assert len(events) == 1  # green alert filtered
    ev = events[0]
    assert ev.modality.value == "official"
    assert ev.payload["alert_level"] == "orange"
    assert ev.payload["hazard"] == "earthquake"


def test_mastodon_parse_strips_html():
    events = parse_mastodon(MASTODON_STATUSES, "mastodon", "earthquake")
    assert len(events) == 1
    ev = events[0]
    assert "<p>" not in ev.payload["text"]
    assert "earthquake" in ev.payload["text"]
    assert ev.payload["lat"] == 31.63
    assert ev.payload["author"] == "x@mastodon.social"  # account.acct extraction


def test_news_parse():
    events = parse_news(NEWS_XML, "news_rss", "https://feeds.bbci.co.uk/world/rss.xml")
    assert len(events) == 1
    ev = events[0]
    assert ev.payload["outlet"] == "feeds.bbci.co.uk"
    assert "Earthquake" in ev.payload["title"]


def test_openweather_parse():
    ev = parse_current(OWM_JSON, "openweather", "Marrakesh")
    assert ev.payload["rain_1h_mm"] == 26.0
    assert ev.payload["wind_speed_ms"] == 9.0
    assert ev.occurred_at.tzinfo is not None


def test_circuit_breaker_opens_after_failures():
    from argus.ingestion.base import CircuitBreaker

    cb = CircuitBreaker("test", max_failures=2, cooldown_s=60)
    assert cb.state == 0
    cb.record_failure()
    cb.record_failure()
    assert cb.state == 1  # OPEN
    cb.record_success()
    assert cb.state == 0


# ── live fetch behaviour (httpx.MockTransport, zero network) ──────────────

MASTODON_RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>mastodon #earthquake</title>
<item>
  <title>@someone</title>
  <link>https://mastodon.social/@someone/222</link>
  <guid>rss-222</guid>
  <pubDate>Fri, 08 Sep 2023 22:20:00 GMT</pubDate>
  <description>&lt;p&gt;Tremors felt in &lt;b&gt;Marrakesh&lt;/b&gt; right now&lt;/p&gt;</description>
</item>
</channel></rss>
"""


async def test_mastodon_falls_back_to_second_instance_on_429(settings, bus, lake):
    settings.ingest.mastodon_hashtags = "earthquake"
    settings.ingest.mastodon_instances = "mastodon.social,mas.to"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "mastodon.social":
            return httpx.Response(429)
        return httpx.Response(200, json=MASTODON_STATUSES)

    conn = MastodonConnector(settings, bus, lake)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        events = await conn.fetch(client)
    assert len(events) == 1
    assert events[0].payload["hashtag"] == "earthquake"
    assert events[0].payload["lat"] == 31.63  # API path keeps geo metadata


async def test_mastodon_falls_back_to_rss_bridge_after_429s(settings, bus, lake):
    settings.ingest.mastodon_hashtags = "earthquake"
    settings.ingest.mastodon_instances = "mastodon.social"
    settings.ingest.mastodon_rss_url = "https://bridge.example/rss?tag={tag}"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "bridge.example":
            assert request.url.params["tag"] == "earthquake"
            return httpx.Response(200, text=MASTODON_RSS)
        return httpx.Response(429)

    conn = MastodonConnector(settings, bus, lake)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        events = await conn.fetch(client)
    assert len(events) == 1
    assert events[0].payload["lat"] is None  # bridge entries carry no geo
    assert "Marrakesh" in events[0].payload["text"]
    # event id falls back through guid → link → text; guid wins here
    from argus.domain.ids import event_id

    assert events[0].event_id == event_id("mastodon", "rss-222")


async def test_mastodon_hard_error_does_not_fall_through(settings, bus, lake):
    settings.ingest.mastodon_hashtags = "earthquake"
    settings.ingest.mastodon_instances = "mastodon.social,mas.to"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    conn = MastodonConnector(settings, bus, lake)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert await conn.fetch(client) == []


async def test_news_rss_partial_failure_keeps_good_feeds(settings, bus, lake):
    settings.ingest.news_feeds = "https://bad.example/rss.xml,https://good.example/rss.xml"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "bad.example":
            return httpx.Response(500)
        return httpx.Response(200, text=NEWS_XML)

    conn = NewsRssConnector(settings, bus, lake)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        events = await conn.fetch(client)
    assert len(events) == 1
    assert events[0].payload["outlet"] == "good.example"


async def test_news_rss_total_failure_raises(settings, bus, lake):
    settings.ingest.news_feeds = "https://bad.example/rss.xml"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    conn = NewsRssConnector(settings, bus, lake)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPError):
            await conn.fetch(client)


def test_build_connectors_respects_live_sources_allowlist(settings, bus, lake):
    settings.ingest.firms_map_key = ""
    settings.ingest.openweather_api_key = ""
    settings.ingest.live_sources = "usgs,mastodon"
    sources = {c.source for c in build_connectors(settings, bus, lake)}
    assert sources == {"usgs", "mastodon"}


def test_build_connectors_unknown_source_ignored(settings, bus, lake):
    settings.ingest.firms_map_key = ""
    settings.ingest.openweather_api_key = ""
    settings.ingest.live_sources = "usgs,bogus"
    sources = {c.source for c in build_connectors(settings, bus, lake)}
    assert sources == {"usgs"}
