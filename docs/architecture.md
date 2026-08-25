# ARGUS architecture

ARGUS turns a firehose of crisis signals into **verified, evidenced,
actionable claims** — with every decision traceable end to end.

```
┌─────────────────────────────────────────────────────────────────────┐
│ 1 · INGESTION MESH                                                  │
│   USGS · GDACS · NASA FIRMS · OpenWeather · Mastodon · News RSS     │
│   circuit breakers + retry/backoff → event bus → Parquet lake       │
└──────────────┬──────────────────────────────────────────────────────┘
               │ topics: raw.{seismic,weather,satellite,social,news}
┌──────────────▼──────────────────────────────────────────────────────┐
│ 2 · PERCEPTION AGENTS (one per modality)                            │
│   raw text/geojson/csv → structured Observation                     │
│   {claim_type, location, confidence, specificity, severity}         │
│   near-dup collapse (TF-IDF/Qdrant) · LLM enrichment optional       │
└──────────────┬──────────────────────────────────────────────────────┘
               │ topic: observations
┌──────────────▼──────────────────────────────────────────────────────┐
│ 3 · VERIFICATION MESH            ◄── the differentiator             │
│   deterministic claim_id → merge → noisy-OR over trust-weighted     │
│   evidence → adversarial CriticAgent (contradiction/negation)       │
│   → verified | pending | escalated→human review | rejected          │
│   adaptive EMA trust per (agent, claim_type)                        │
└──────────────┬──────────────────────────────────────────────────────┘
               │ topics: claims.{verified,pending,escalated,rejected}
┌──────────────▼──────────────────────────────────────────────────────┐
│ 4 · PLANNING & SIMULATION                                           │
│   deterministic priority ranking · asset assignment                 │
│   heuristic fire/flood spread simulation (indicative only)          │
└──────────────┬──────────────────────────────────────────────────────┘
               │
┌──────────────▼──────────────────────────────────────────────────────┐
│ 5 · ACTION & INTERFACE                                              │
│   FastAPI (public evidence-trail API) · WebSocket live feed         │
│   React/deck.gl ops dashboard · HMAC-signed alert webhooks/Slack    │
│   Prometheus metrics · Grafana                                      │
└─────────────────────────────────────────────────────────────────────┘
```

## Key mechanisms

- **Claim identity** — `sha256(type|geohash5|15min)[:16]`; replays are
  idempotent ([ADR-0002](adrs/0002-deterministic-claim-ids.md)).
- **Consensus** — noisy-OR of trust×confidence, ≥2 modalities to verify,
  escalation band for "maybe"
  ([ADR-0003](adrs/0003-noisy-or-consensus.md)).
- **Trust** — per-(agent, claim_type) EMA updated from outcomes
  ([ADR-0006](adrs/0006-ema-trust.md)).
- **Critic** — contradiction pairs (flood↔fire), negation ("no flooding",
  "hoax"), speculation-only language; multiplicative penalty.
- **Evidence trail** — every claim persists its supporting observations *and*
  trace spans (`perceive`, `verify`, …), exposed at `GET /claims/{id}`.

## Degradation ladder

| Level | Services | Command |
|-------|----------|---------|
| Laptop demo | none | `argus demo` |
| Dev server | none (SQLite + memory bus) | `argus serve` |
| Production-ish | compose stack | `docker compose up -d` |

See [ADR-0001](adrs/0001-graceful-degradation.md).

## Module map

| Path | Role |
|------|------|
| `src/argus/domain/` | pure models: Observation, Claim, geohash, IDs |
| `src/argus/bus/` | EventBus protocol: memory / Kafka, DLQ routing |
| `src/argus/store/` | SQLAlchemy async ORM + Repository |
| `src/argus/lake/` | Parquet writer (local dir or S3) |
| `src/argus/ingestion/` | connectors with breaker + retry |
| `src/argus/agents/perception/` | five modality specialists |
| `src/argus/vectors/` | TF-IDF local index / Qdrant dedup |
| `src/argus/verification/` | consensus, critic, trust, mesh |
| `src/argus/planning/` | planner + spread simulation |
| `src/argus/alerts/` | signed webhook/Slack dispatch |
| `src/argus/api/` | FastAPI factory, routers, WS stream |
| `eval/` | dataset builder, replay scoring, CI gate |
