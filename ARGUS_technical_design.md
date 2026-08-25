# ARGUS — Technical Design Document

*Companion to `ARGUS_project_proposal.md`. This document is the deep conception: data models, agent logic, algorithms, APIs, infra, and evaluation methodology, so you can start implementing directly from it.*

---

## 1. Requirements

### Functional
- Ingest multi-modal crisis signals (seismic, weather, satellite fire hotspots, social posts, news) in near real time.
- Convert raw signals into structured, confidence-scored observations via specialist agents.
- Cross-validate observations from independent modalities before marking a claim "verified."
- Escalate ambiguous or contradicted claims to a human review queue instead of auto-publishing.
- Propose response priorities and simple risk projections from verified claims.
- Expose a live map/dashboard and an alert-dispatch mechanism.
- Provide a full evidence trail for every verified claim (explainability).

### Non-functional
- **Latency:** raw signal → verified claim in well under an hour for corroborated events; single-source claims stay "pending" until corroborated or timed out.
- **Throughput:** sustain a synthetic load test of 500–2,000 events/sec through the ingestion layer (this is your headline "big data" number — measure it honestly, don't estimate it).
- **Cost:** must run entirely on free-tier APIs and low-cost/self-hosted infra. No paid data licenses.
- **Reproducibility:** every historical backtest must be re-runnable from raw archived data, not live APIs, so results don't silently change over time.

### Constraints
- Solo build, 3–6 months, evenings/weekends realistic pace.
- No access to restricted data (no paid Twitter/X API, no private health records, no gated satellite tasking).
- Should be demoable on a single machine (docker-compose) with an optional small cloud deploy for the load test.

---

## 2. High-level architecture

```
 [USGS] [GDACS] [FIRMS] [OpenWeather] [OSM] [Mastodon/Bluesky] [News RSS]
     \       \       \        |          |         |              /
      \       \       \       |          |         |             /
       -------------------  INGESTION MESH  -------------------
                  (connectors -> event bus -> data lake)
                              |
                     PERCEPTION AGENTS
        (SeismicAgent, WeatherAgent, SocialSignalAgent,
              SatelliteAgent, NewsAgent)
                              |
                    VERIFICATION MESH
      (consensus scoring + CriticAgent + trust scorer)
                        /            \
              [verified claims]   [human review queue]
                        \            /
                    PLANNING & SIMULATION
              (PlannerAgent, SimulationAgent)
                              |
                  DASHBOARD + ALERT DISPATCH
```

### Storage choices
| Store | Purpose | Why |
|---|---|---|
| Redpanda (Kafka-API compatible) | Event bus | Single binary, no ZooKeeper, realistic Kafka-skill claim without the ops overhead of a real Kafka cluster for a solo project |
| Postgres (+ TimescaleDB extension) | Claims, agent trust scores, human review queue | Relational integrity for claim state machine; Timescale for time-series query performance |
| Qdrant | Embedding index over observation text | Dedup near-duplicate social posts, semantic similarity search for the critic agent |
| Parquet on MinIO (S3-compatible) | Raw event archive | Cheap, replayable, used for backtesting and audits |

---

## 3. Data model

### 3.1 Kafka/Redpanda topics

| Topic | Producer | Consumer | Purpose |
|---|---|---|---|
| `raw.seismic.events` | USGS connector | SeismicAgent | Raw quake feed |
| `raw.weather.events` | OpenWeather connector | WeatherAgent | Raw weather feed |
| `raw.social.posts` | Mastodon/Bluesky connector | SocialSignalAgent | Raw public posts |
| `raw.satellite.hotspots` | FIRMS connector | SatelliteAgent | Raw fire/thermal hotspots |
| `raw.news.articles` | News RSS connector | NewsAgent | Raw news items |
| `perception.observations` | Perception agents | Verification mesh | Structured, confidence-scored observations |
| `verification.claims.pending` | Verification mesh | Dashboard, human queue | Claims awaiting corroboration or review |
| `verification.claims.verified` | Verification mesh | Planning agents, dashboard, alert dispatch | Confirmed claims |
| `verification.claims.rejected` | Verification mesh | Audit log | Claims that failed verification, kept for eval |
| `alerts.dispatch` | Planning layer | Webhook/Slack/SMS worker | Outbound notifications |

Each topic has a matching **dead-letter topic** (`*.dlq`) for malformed or unprocessable messages — nothing silently disappears.

### 3.2 Observation schema (perception.observations)

```json
{
  "observation_id": "uuid",
  "agent_id": "SeismicAgent-v1",
  "modality": "seismic",
  "claim_type": "earthquake",
  "location": { "lat": 31.128, "lon": -8.429, "geohash": "sn8k3" },
  "timestamp": "2026-08-24T09:12:00Z",
  "confidence": 0.82,
  "summary": "Short natural-language description",
  "raw_evidence_ref": "s3://argus-lake/raw/seismic/2026/08/24/....parquet",
  "source_url": "https://earthquake.usgs.gov/..."
}
```

### 3.3 Claim schema (Postgres `claims` table)

```json
{
  "claim_id": "hash(claim_type + geohash + time_bucket)",
  "claim_type": "flood | earthquake | fire | other",
  "location": { "lat": 31.128, "lon": -8.429, "geohash": "sn8k3" },
  "first_seen": "timestamp",
  "last_updated": "timestamp",
  "status": "pending | verified | rejected | escalated",
  "supporting_observations": [
    { "observation_id": "...", "agent_id": "...", "modality": "...", "confidence": 0.82 }
  ],
  "verification_score": 0.0,
  "critic_flags": [ { "type": "contradiction", "detail": "...", "ref_claim_id": "..." } ],
  "human_review": { "reviewer": null, "decision": null, "note": null }
}
```

**Claim ID is deterministic** (hash of type + geohash + a time bucket, e.g. 15-minute window) so that repeated observations of the same real-world event merge into one claim instead of spawning duplicates — this single design choice removes a huge class of bugs.

---

## 4. Agent designs

Each perception agent shares a `BaseAgent` interface: `ingest(raw_event) -> Observation`. This uniformity is what makes the verification mesh modality-agnostic.

| Agent | Input | Core logic | Output confidence driver |
|---|---|---|---|
| `SeismicAgent` | USGS quake feed | Mostly a structured pass-through; LLM used to generate a plain-language summary and flag anomalies (e.g. unusual depth/magnitude combos) | USGS-reported magnitude + review status (automatic vs reviewed) |
| `WeatherAgent` | OpenWeather + forecast deltas | Detects severe-weather thresholds crossed (rainfall rate, wind speed) relevant to flood/storm claims | Deviation from historical norms for that location |
| `SatelliteAgent` | NASA FIRMS hotspots | Clusters nearby hotspots into a single fire event, estimates spread direction from consecutive passes | Hotspot confidence field FIRMS already provides, weighted by cluster size |
| `SocialSignalAgent` | Public post streams | LLM extracts location, event type, and specificity ("I see smoke" vs "everyone's talking about the fire") from noisy text; embeds and dedups near-identical posts via Qdrant | Specificity + corroboration count within the same geohash/time window |
| `NewsAgent` | RSS/news items | LLM extracts structured claims from articles, tags source outlet | Outlet reliability tier (maintain a small static allowlist you curate, documented in the repo) |

**Example agent prompt skeleton (SocialSignalAgent):**

```
You are extracting structured crisis observations from public social posts.
Given a post, return JSON only:
{
  "is_crisis_relevant": bool,
  "claim_type": "flood|earthquake|fire|other|none",
  "location_mentioned": string or null,
  "specificity": "eyewitness|secondhand|speculation",
  "summary": string
}
Do not infer a location if none is stated or clearly implied. Do not
fabricate specificity — if uncertain, choose "speculation".
```

Keep every agent prompt **schema-constrained** (structured output, not free text) — this is what makes the verification mesh mechanical rather than another LLM guessing on top of an LLM.

---

## 5. Verification mesh — the core algorithm

This is the part worth spending your best engineering time on.

### 5.1 Consensus scoring

For a claim with supporting observations from a set of agents `i`, each with trust-weighted confidence `w_i · c_i`:

```
verification_score = 1 − Π (1 − w_i · c_i)      [noisy-OR combination]
```

- `c_i` = the observation's own confidence (0–1).
- `w_i` = the agent's **historical trust score** (see 5.3), not a fixed constant — this is what makes the mesh adaptive rather than a hardcoded rule set.
- A claim only moves from `pending` to `verified` if:
  1. `verification_score ≥ 0.70`, **and**
  2. observations come from **at least 2 independent modalities** (a single agent being very confident is never enough — this is the whole point of the mesh).

### 5.2 Critic agent

Before a claim is finalized, `CriticAgent` runs a contradiction pass:
- Queries Qdrant + Postgres for other claims/observations in the same geohash + time window.
- Specifically looks for **disconfirming** evidence (e.g. an official feed reporting "road clear" against a social claim of "road flooded").
- If a contradiction is found: apply a penalty multiplier to `verification_score` and append a `critic_flags` entry.
- If the penalized score lands in a **borderline band** (e.g. 0.55–0.70), the claim is routed to `escalated` (human review) instead of being auto-rejected or auto-verified — this is the honest, safety-conscious design choice to highlight in an interview.

### 5.3 Trust scoring (adaptive)

After a claim is resolved — either through backtesting ground truth or human review confirmation — each contributing agent's trust score updates via an exponential moving average:

```
w_i(t+1) = α · outcome_i + (1 − α) · w_i(t)
```

where `outcome_i` is 1 if that agent's observation was correct, 0 if not, and `α` (e.g. 0.1) controls how fast trust adapts. Store trust scores per-agent **and per-claim-type** (a news source might be reliable for earthquakes but noisy for social-unrest-adjacent claims) — this granularity is a nice, defensible detail to mention when someone asks "how does it actually learn."

---

## 6. Planning & simulation layer

- `PlannerAgent` takes the current set of verified claims in a region and proposes a ranked priority list using a simple constraint model (e.g. population density × claim severity × distance from known response assets), with the LLM used to generate the human-readable rationale, not the ranking itself — keep the actual math deterministic and auditable.
- `SimulationAgent` is intentionally lightweight: a heuristic flood-spread or fire-spread projection (e.g. cellular-automaton style spread from FIRMS hotspots using wind data), not a full physics model. Be upfront in the README that this is a decision-support heuristic, not a certified hazard model — that honesty is itself good engineering judgment to demonstrate.

---

## 7. API design (FastAPI)

| Endpoint | Method | Purpose |
|---|---|---|
| `/claims` | GET | List claims, filterable by `status`, `bbox`, `claim_type`, `since` |
| `/claims/{id}` | GET | Full claim detail including evidence trail |
| `/claims/{id}/review` | POST | Submit a human review decision (confirm/reject) |
| `/agents/{id}/trust` | GET | Current and historical trust score for an agent |
| `/alerts/subscribe` | POST | Register a webhook for a region/claim type |
| `/stream/claims` | WebSocket | Live feed for the dashboard |
| `/health` | GET | Liveness/readiness probe |
| `/metrics` | GET | Prometheus scrape endpoint |

Keep the public read API (`/claims`, `/stream/claims`) unauthenticated and rate-limited — part of the point is public transparency. Write endpoints (`/review`) require auth.

### Error handling
- Every external connector wraps calls in retry-with-exponential-backoff and a circuit breaker (open after N consecutive failures, half-open probe after a cooldown).
- Malformed messages go to the topic's `.dlq` with the original payload + error reason, never silently dropped.
- All claim mutations are idempotent (deterministic claim IDs), so replaying the ingestion pipeline for backtesting never creates duplicate state.

---

## 8. Repository structure

```
argus/
  agents/
    perception/
      base_agent.py
      seismic_agent.py
      weather_agent.py
      satellite_agent.py
      social_agent.py
      news_agent.py
    verification/
      consensus.py
      critic_agent.py
      trust_scorer.py
    planning/
      planner_agent.py
      simulation_agent.py
  ingestion/
    connectors/
      usgs.py
      gdacs.py
      firms.py
      openweather.py
      mastodon.py
      news_rss.py
    streaming/
      producers.py
      consumers.py
  api/
    main.py
    routers/
    schemas/
  frontend/
    src/
  eval/
    backtest_runner.py
    metrics.py
    datasets/
      2023_al_haouz_earthquake/
      2023_libya_floods/
  infra/
    docker-compose.yml
    k8s/
    terraform/            # optional, stretch goal
  .github/workflows/
    ci.yml                # lint, test, build
    eval-gate.yml          # fails the build if backtest precision regresses
  docs/
    adrs/                  # architecture decision records
  README.md
  CONTRIBUTING.md
```

---

## 9. CI/CD and the evaluation harness

The single most differentiating engineering habit you can show here: **make the eval harness a CI gate, not a side script.**

- `eval-gate.yml` runs `backtest_runner.py` against the archived historical datasets on every PR touching `agents/` or `verification/`.
- It computes precision/recall of verified claims against the curated ground truth for each event, and **fails the build** if precision drops below a checked-in threshold.
- This is the same discipline as a model-regression test in a real MLOps pipeline — and it's rare enough in portfolio projects that it stands out on its own.

### Evaluation methodology
1. For each historical event, assemble a ground-truth timeline manually from post-event official reports (a curated JSON file, documented sources).
2. Replay archived raw data through the pipeline with timestamps shifted to "now" so agents behave exactly as they would live.
3. Compare the system's `verified` claims against ground truth:
   - **Precision** = verified claims that match a real event / total verified claims.
   - **Recall** = real events matched by a verified claim / total real events in ground truth.
   - **Time-to-verification** = latency from first raw signal to `verified` status.
4. Track all three over time in Grafana so you can show a literal graph of the system improving as you tune the consensus threshold and trust scores.

---

## 10. Scale & reliability

- **Load estimation:** simulate the ingestion mesh with a synthetic replay generator producing 500–2,000 events/sec across topics; this is your honest, measured throughput claim — don't estimate, benchmark and report the real number with hardware specs.
- **Horizontal scaling:** perception agents are stateless consumers — scale by adding consumer instances per Kafka/Redpanda partition. The verification mesh is the one place that needs care, since consensus requires reading related claims; partition by geohash prefix so related claims land on the same consumer.
- **Failover:** Redpanda's built-in replication for the event bus; Postgres with a standard streaming replica; document this as "what a production deployment would add" if you don't have budget to actually run it multi-node — that honesty reads better than overclaiming.
- **Monitoring:** Prometheus + Grafana dashboards for: ingestion lag per topic, verification-mesh throughput, precision/recall trend, agent trust-score distribution, DLQ message rate.

---

## 11. Trade-offs (explicit, so you can defend them in an interview)

| Decision | Choice | Why | What you'd revisit |
|---|---|---|---|
| Event bus | Redpanda over Kafka | Kafka-API compatible, single binary, far less ops overhead for a solo project | Real Kafka cluster if this ever needed multi-team ownership |
| Stream processing | Lightweight async Python consumers over full Spark/Flink cluster | Standing up a Spark cluster for solo-scale data volume is overkill and mostly adds ops burden without proving more skill | Move heavy aggregation jobs to Spark Structured Streaming once event volume genuinely needs it — note this explicitly as a "Phase 6, if scale demands it" |
| Agent orchestration | LangGraph for the verification mesh specifically | Needs explicit, deterministic control flow — a state machine, not free-form agent chat | CrewAI or a simpler function-calling loop for lower-stakes perception agents, since they don't need the same rigor |
| Vector DB | Qdrant | Self-hostable, lightweight, good enough recall for near-duplicate detection at this scale | Managed vector DB if traffic or team size grows |
| Simulation layer | Heuristic spread model, not a physics engine | Physically accurate hazard modeling is its own multi-year research field; a heuristic is honest and still useful for prioritization | Partner with a domain-specific hazard model if this ever left "portfolio project" territory |

---

## 12. Detailed phase breakdown (granular)

**Phase 1 (Weeks 1–3):** repo scaffold, CI skeleton, Docker Compose with Redpanda + Postgres + Qdrant, USGS + GDACS + FIRMS connectors writing to raw topics, basic dead-letter handling.

**Phase 2 (Weeks 4–8):** `BaseAgent` interface, all 5 perception agents with schema-constrained output, unit tests with recorded fixtures (no live API calls in tests), first backtest dataset assembled (Al Haouz earthquake) with a manually curated ground truth.

**Phase 3 (Weeks 9–14):** claim schema + Postgres migrations, consensus scoring, `CriticAgent`, trust scorer with EMA updates, human review queue + minimal review UI, `eval-gate.yml` wired into CI.

**Phase 4 (Weeks 15–20):** `PlannerAgent`, `SimulationAgent`, FastAPI service with all endpoints, React + deck.gl dashboard with live WebSocket feed and evidence-trail modal.

**Phase 5 (Weeks 21–24+):** synthetic load test with measured throughput numbers, second backtest dataset (e.g. a wildfire season) for recall validation across a different claim type, architecture write-up, demo video, optional outreach for real-world feedback.

---

## Next step

Start at the bottom of the stack: `ingestion/connectors/usgs.py` writing to `raw.seismic.events`, plus `agents/perception/seismic_agent.py` consuming it and writing a structured `Observation` to `perception.observations`. That's a complete, testable vertical slice through two layers of the architecture — everything else in this document builds on that pattern being right.
