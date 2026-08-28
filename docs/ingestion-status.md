# Ingestion status — live source health & configuration

Status of every connector in `src/argus/ingestion/connectors/`. Every source
degrades gracefully: failures trip an exponential-backoff retry, then the
per-connector circuit breaker (open after `ARGUS_INGEST_BREAKER_FAILURES=4`
consecutive failures, half-open probe after `ARGUS_INGEST_BREAKER_COOLDOWN_S=120`).
A dead source never stalls the mesh — it just stops contributing until it heals.

Last audit: **2026-08-28** · parser tests: `pytest tests/test_connectors.py tests/test_parsers.py` (fully offline, fixtures in `tests/fixtures/`)

## Source matrix

| Source | Endpoint | Auth | Key required | Status | Fallback |
|--------|----------|------|:---:|:---:|----------|
| **USGS** (seismic) | `https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson` | none | — | ✅ no key, open data | retry → circuit breaker; FDSN endpoint (`fdsnws/event/1/query`) used by backtest/`argus fetch-dataset` |
| **GDACS** (official alerts) | `https://www.gdacs.org/xml/rss.xml` | none | — | ✅ no key, open data | retry → circuit breaker; green/empty alerts skipped by design (orange/red only) |
| **NASA FIRMS** (satellite hotspots) | `https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/VIIRS_SNPP_NRT/{area}/{days}` | `MAP_KEY` in path | 🔑 `NASA_FIRMS_MAP_KEY` | ⚠️ skipped without key (free key from https://firms.modaps.eosdis.nasa.gov/map_key) | retry → circuit breaker; one event per pass carries all hotspots in `ARGUS_INGEST_FIRMS_AREA` (default `-10,30,40,50`) |
| **OpenWeather** (weather) | `https://api.openweathermap.org/data/2.5/weather` | `appid` query param | 🔑 `OPENWEATHER_API_KEY` | ⚠️ skipped without key (free tier) | retry → circuit breaker; iterates `ARGUS_INGEST_OPENWEATHER_CITIES` |
| **Mastodon** (social) | `https://{instance}/api/v1/timelines/tag/{tag}?limit=40` | none (public timelines) | — | ✅ no key; **rate-limit aware** | **429 chain**: instances tried in order (`ARGUS_INGEST_MASTODON_INSTANCES=mastodon.social,mas.to`) → if every instance rate-limits, optional RSS bridge `ARGUS_INGEST_MASTODON_RSS_URL` (`{tag}` placeholder) |
| **News RSS** (news) | curated feed allow-list (`ARGUS_INGEST_NEWS_FEEDS`; default BBC World + Al Jazeera) | none | — | ✅ no key | per-feed isolation: one dead feed never kills the rest; only a **total** outage raises (so retry/breaker act) — see [ADR-0009](adrs/0009-outlet-tiering.md) |
| Synthetic | offline generator | — | — | 🧪 demo/loadtest only | never registered in live mode |

## Rate limits & observed behaviour (manual spot-checks 2026-08-28)

| Source | Poll cadence | Notes |
|--------|--------------|-------|
| USGS | `ARGUS_INGEST_INTERVAL_SECONDS` (default 60 s) | 1-day M2.5+ feed; small (tens of KB), updates every few minutes. Latency typically < 1 s. |
| GDACS | same | RSS of active alerts; sparse — quiet days mean zero events, which is correct. |
| FIRMS | same | Free key is nominally rate-limited (~several requests/min); 60 s polling of one area is well inside. CSV can be empty in the area window → zero events. |
| OpenWeather | same | Free tier: 60 calls/min; 4 cities at 60 s cadence is fine. |
| Mastodon | per hashtag, per poll | mastodon.social's unauthenticated tag timelines return **429** under load — that is the failure mode this connector is built around. The instance chain + RSS bridge exist because it *will* happen. RSS-bridge entries have no geo metadata, so the SocialSignalAgent only keeps them when it can geocode the text. |
| News RSS | per feed, per poll | Feeds are cached upstream for minutes; expect duplicate item IDs across polls — event dedup (`event_id` hashing) absorbs them. |

> Latencies are qualitative spot-checks, not SLAs. No source is under our
> control; the breaker exists precisely because public endpoints wobble.

## Live-mode wiring

`argus run` registers every connector where `is_configured()` is true
(key-backed connectors self-skip and log *"connector X skipped (missing API
key)"*). To run a subset:

```bash
# only the two keyless, high-signal sources
ARGUS_INGEST_LIVE_SOURCES=usgs,news_rss argus run
```

`ARGUS_INGEST_LIVE_SOURCES` accepts a comma-separated allow-list of:
`usgs, gdacs, firms, openweather, mastodon, news_rss`. Unknown names are
ignored with a warning. Empty (default) = all configured sources.

## Test coverage (offline)

| Concern | Test |
|---------|------|
| USGS geojson parsing | `test_usgs_parse` |
| GDACS RSS parsing + orange/red filter | `test_gdacs_parse_skips_green` |
| FIRMS CSV parsing | `test_firms_parse` |
| OpenWeather parsing | `test_openweather_parse` |
| Mastodon status parsing | `test_mastodon_parse_strips_html` (+ `tests/test_parsers.py`) |
| Mastodon **429 → instance fallback → RSS bridge** | `test_mastodon_falls_back_to_second_instance_on_429`, `test_mastodon_falls_back_to_rss_bridge_after_429s` (httpx.MockTransport) |
| News RSS partial vs total failure | `test_news_rss_partial_failure_keeps_good_feeds`, `test_news_rss_total_failure_raises` (httpx.MockTransport) |
| Circuit breaker opens after N failures | `test_circuit_breaker_opens_after_failures` |
| Live-source allow-list | `test_build_connectors_respects_live_sources_allowlist`, `test_build_connectors_unknown_source_ignored` |

All in `tests/test_connectors.py`, fully offline.
