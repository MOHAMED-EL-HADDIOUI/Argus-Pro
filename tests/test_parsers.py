"""Connector parsers: branch coverage for USGS/GDACS/FIRMS/Mastodon/RSS.

Every parser is pure — fixtures in, RawEvents out, no network.
"""

from __future__ import annotations

from argus.domain.ids import event_id
from argus.ingestion.connectors.firms import parse_csv as parse_firms
from argus.ingestion.connectors.gdacs import (
    _entry_coords,
    _entry_hazard,
    _entry_time,
    _entry_to_event,
)
from argus.ingestion.connectors.mastodon import parse_statuses
from argus.ingestion.connectors.news_rss import _outlet_from_url
from argus.ingestion.connectors.news_rss import parse_feed as parse_rss
from argus.ingestion.connectors.usgs import parse_geojson

# -- USGS -------------------------------------------------------------------


def usgs_feature(**overrides):
    feature = {
        "id": "us7000kufc",
        "properties": {
            "mag": 6.8,
            "time": 1694220677870,
            "place": "Al Haouz, Morocco",
            "tsunami": 0,
            "status": "reviewed",
            "sig": 800,
            "magType": "mww",
            "code": "7000kufc",
            "url": "https://earthquake.usgs.gov/e",
        },
        "geometry": {"coordinates": [-8.42, 31.06, 19.0]},
    }
    feature["properties"].update(overrides.pop("properties", {}))
    feature.update(overrides)
    return feature


def test_usgs_full_feature():
    events = parse_geojson({"features": [usgs_feature()]}, "usgs")
    assert len(events) == 1
    ev = events[0]
    assert ev.modality.value == "seismic"
    assert ev.payload["external_id"] == "7000kufc"  # code wins over id
    assert ev.payload["magnitude"] == 6.8 and ev.payload["depth_km"] == 19.0
    assert ev.occurred_at.tzinfo is not None


def test_usgs_missing_coords_and_time_skipped():
    no_geo = usgs_feature(geometry=None)
    assert parse_geojson({"features": [no_geo]}, "usgs") == []
    no_props = {"id": "x1", "properties": {}, "geometry": {"coordinates": [-8.42, 31.06, 19.0]}}
    assert parse_geojson({"features": [no_props]}, "usgs") == []  # no timestamp


def test_usgs_key_fallbacks():
    f = usgs_feature()
    del f["properties"]["code"]
    ev = parse_geojson({"features": [f]}, "usgs")[0]
    assert ev.event_id == event_id("usgs", "us7000kufc")  # falls back to feature id
    f2 = usgs_feature(id=None)
    del f2["properties"]["code"]
    ev2 = parse_geojson({"features": [f2]}, "x")[0]
    assert ev2.payload["external_id"].startswith("31.06,-8.42")  # last resort: coords+ts


# -- GDACS -------------------------------------------------------------------


class Entry:
    """Feedparser entries expose attrs AND dict.get — mimic both."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    def get(self, key, default=None):
        return self.__dict__.get(key, default)


def gdacs_entry(**kw):
    base = dict(
        title="Flood Alert in Morocco",
        gdacs_alertlevel="orange",
        gdacs_latitude=31.1,
        gdacs_longitude=-8.3,
        gdacs_eventid="GDACS-1001",
        gdacs_severity=0.8,
        gdacs_country="Morocco",
        published="Tue, 12 Sep 2023 10:00:00 GMT",
        link="https://gdacs.org/report/1",
        id="gid-1",
    )
    base.update(kw)
    return Entry(**base)


def test_gdacs_entry_to_event():
    ev = _entry_to_event("gdacs", gdacs_entry())
    assert ev.modality.value == "official"
    assert ev.payload["hazard"] == "flood"
    assert ev.payload["alert_level"] == "orange"


def test_gdacs_green_and_missing_alert_level_skipped():
    assert _entry_to_event("g", gdacs_entry(gdacs_alertlevel="green")) is None
    assert _entry_to_event("g", gdacs_entry(gdacs_alertlevel="")) is None


def test_gdacs_coord_regex_fallback():
    entry = gdacs_entry(gdacs_latitude=None, gdacs_longitude=None, gdacs_coordinates="31.5, -7.2")
    assert _entry_coords(entry) == (31.5, -7.2)


def test_gdacs_no_coords_skipped():
    entry = gdacs_entry(gdacs_latitude=None, gdacs_longitude=None)
    assert _entry_to_event("g", entry) is None


def test_gdacs_bad_published_falls_back():
    entry = gdacs_entry(published="not-a-date")
    assert _entry_time(entry).tzinfo is not None
    entry2 = gdacs_entry(published=None)
    assert _entry_time(entry2).tzinfo is not None


def test_gdacs_hazard_map():
    assert _entry_hazard("Wildfire near forest") == "wildfire"
    assert _entry_hazard("Cyclone approaching") == "cyclone"
    assert _entry_hazard("Earthquake M6.8") == "earthquake"
    assert _entry_hazard("Mystery event") == "other"


# -- FIRMS -------------------------------------------------------------------

FIRMS_CSV = (
    "latitude,longitude,bright_ti4,frp,confidence,daynight,satellite,acq_date,acq_time\n"
    "31.10,-8.30,340.2,12.5,n,D,S-NPP,2023-09-12,1836\n"
    "31.11,-8.29,341.0,,h,N,S-NPP,2023-09-12,1900\n"
)


def test_firms_parses_hotspot_pass():
    events = parse_firms(FIRMS_CSV, "firms")
    assert len(events) == 1
    hotspots = events[0].payload["hotspots"]
    assert len(hotspots) == 2
    assert hotspots[0]["confidence"] == 0.7  # 'n' -> nominal
    assert hotspots[1]["frp"] is None  # blank frp -> None
    assert events[0].payload["count"] == 2


def test_firms_skips_bad_rows_and_empty():
    bad = "latitude,longitude\nnotnum,5\n"
    assert parse_firms(bad, "firms") == []
    header_only = (
        "latitude,longitude,bright_ti4,frp,confidence,daynight,satellite,acq_date,acq_time\n"
    )
    assert parse_firms(header_only, "firms") == []


def test_firms_bad_acq_time_falls_back_now():
    csv_bad_time = "latitude,longitude,confidence,acq_date,acq_time\n31.1,-8.3,n,2023-09-12,9999\n"
    events = parse_firms(csv_bad_time, "firms")
    assert len(events) == 1  # row kept, timestamp fell back to now


# -- Mastodon ----------------------------------------------------------------


def masto_status(**kw):
    base = {
        "id": "111",
        "content": "<p>Strong <b>shaking</b> reported</p>",
        "created_at": "2023-09-08T22:11:00.000Z",
        "account": {"acct": "someone@example"},
        "language": "en",
        "url": "https://mastodon.social/@someone/111",
        "place": {"latitude": 31.06, "longitude": -8.42, "name": "Al Haouz"},
    }
    base.update(kw)
    return base


def test_mastodon_full_status():
    events = parse_statuses([masto_status()], "mastodon", "earthquake")
    assert events[0].payload["text"] == "Strong shaking reported"
    assert events[0].payload["lat"] == 31.06
    assert events[0].payload["author"] == "someone@example"


def test_mastodon_empty_content_skipped():
    assert parse_statuses([masto_status(content="   ")], "mastodon", "t") == []


def test_mastodon_created_at_variants():
    bad = parse_statuses([masto_status(created_at="nope")], "m", "t")[0]
    assert bad.occurred_at.tzinfo is not None
    missing = parse_statuses([masto_status(created_at=None)], "m", "t")[0]
    assert missing.occurred_at.tzinfo is not None


def test_mastodon_id_falls_back_to_text():
    ev = parse_statuses([masto_status(id=None)], "m", "t")[0]
    assert ev.event_id  # derived from text hash instead of the missing id


# -- News RSS ----------------------------------------------------------------

RSS_XML = """<?xml version="1.0"?>
<rss version="2.0"><channel>
<title>T</title>
<item><title>Quake hits Morocco</title><description>Damage reported</description>
<pubDate>Tue, 12 Sep 2023 10:00:00 GMT</pubDate><link>https://example.org/a</link></item>
<item><summary>no title here</summary></item>
</channel></rss>"""


def test_news_rss_parse_feed():
    events = parse_rss(RSS_XML, "news_rss", "https://www.example.org/rss.xml")
    assert len(events) == 1  # the title-less item is skipped
    assert events[0].modality.value == "news"
    assert events[0].payload["outlet"] == "example.org"  # www stripped
    assert events[0].payload["summary"] == "Damage reported"


def test_outlet_from_url_edge_cases():
    assert _outlet_from_url("https://www.bbc.co.uk/x") == "bbc.co.uk"
    assert _outlet_from_url("not a url") == "unknown"
