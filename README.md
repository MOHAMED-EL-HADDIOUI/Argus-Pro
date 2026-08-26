# ARGUS — open-source multi-agent crisis intelligence

ARGUS turns a firehose of crisis signals — seismic feeds, weather alerts,
satellite hotspots, social media, news wires, official statements — into
**verified, evidenced, actionable claims**, and shows its work: every claim
carries a public evidence trail from raw signal to response plan.

**The differentiator is the verification mesh.** ARGUS does not publish what a
single feed says. Claims verify only when *independent modalities* corroborate
under noisy-OR consensus, survive an adversarial critic pass, and come from
agents with earned trust. Anything in between goes to a human review queue.

```text
ingest ──► perceive ──► verify ──► plan ──► act
6 sources   6 agents     noisy-OR    ranking    API + live map
            structured   + critic    + spread   + signed alerts
            confidence   + EMA trust simulation
```

## Quickstart (zero services)

```bash
python -m venv .venv
.venv/Scripts/pip install -e .        # POSIX: .venv/bin/pip
argus demo                            # synthetic Al Haouz-style quake scenario
```

`demo` runs the full mesh in-process: connectors → agents → verification →
planning → alerts, then prints the resulting claims with their evidence.

Serve the API + dashboard:

```bash
argus init-db
uvicorn --factory argus.api.main:create_app --port 8000   # or: argus serve
cd frontend && npm install && npm run dev                 # http://localhost:5173
```

- API docs: <http://localhost:8000/docs>
- Live map dashboard: <http://localhost:5173> (WebSocket feed, review queue,
  evidence-trail drawer, agent-trust view)
- Metrics: <http://localhost:8000/metrics>

## Full stack

```bash
docker compose up -d     # Redpanda · Postgres/TimescaleDB · Qdrant · MinIO
                         # Prometheus · Grafana (http://localhost:3001) · argus-api
```

Every infrastructure boundary degrades gracefully — the same code runs on an
in-memory bus + SQLite (default) or Kafka + Postgres ([ADR-0001]). Selection is
environment-driven; see [.env.example](.env.example).

## API security posture

The dashboard-facing API is **read-open, write-closed**:

- Reads (`GET /claims`, `/agents`, `/health`, WebSocket stream) need no auth.
- Writes (`POST /claims/{id}/review`, `/alerts/subscribe`) are **fail-closed**:
  with no token configured they return `503`. Set `ARGUS_API_TOKEN` and pass it
  as the `X-API-Token` header — or opt into open writes for local dev only via
  `ARGUS_ALLOW_OPEN_WRITES=1`.
- Subscriber webhook URLs are validated against an SSRF egress guard at
  subscribe time **and** re-checked immediately before every dispatch (scheme
  allowlist, no embedded credentials, DNS must resolve outside
  private/link-local/metadata ranges).
- Grafana in the compose stack requires admin login (no anonymous access);
  Postgres/MinIO/Qdrant ports are not published to the host.

## How verification works

1. **Claim identity** — `sha256(type|geohash5|15min-bucket)[:16]`; independent
   observations of the same event merge deterministically ([ADR-0002]).
2. **Consensus** — `score = 1 − Π(1 − trust·confidence)` over supporting
   observations. Verify requires score ≥ 0.70 **and** ≥ 2 distinct modalities.
3. **Escalation band** — scores in [0.55, 0.70), or any contradicted high
   scorer, route to human review instead of auto-deciding ([ADR-0003]).
4. **Critic** — penalises contradiction pairs (flood↔fire…), negation language
   ("no flooding", "hoax"), speculation-only evidence.
5. **Trust** — per-(agent, claim_type) EMA updated from outcomes; repeatedly
   wrong agents fade out of the consensus automatically ([ADR-0006]).
6. **One decision, one alert** — corroboration refreshes scores but only the
   first status change books trust/metrics/alerts ([ADR-0010]).

Everything above is exposed publicly: `GET /claims/{id}` returns the claim,
its observations, critic flags, trace spans, human reviews and alerts sent.

## Evaluation (the honest part)

The CI eval gate replays a labelled dataset through the full pipeline and fails
the build on precision/recall regressions:

- Dataset `al_haouz_2023`: **real** USGS seismicity for the 2023 M6.8 Morocco
  earthquake + labelled synthetic social/news/official streams (hoaxes and
  noise included). Provenance table in
  [eval/datasets/al_haouz_2023/README.md](eval/datasets/al_haouz_2023/README.md),
  methodology in [docs/evaluation.md](docs/evaluation.md).

```bash
python -m eval.datasets.build_al_haouz      # fetch real USGS data (~network)
python -m eval.backtest_runner al_haouz_2023 --strict
```

### Measured results

<!-- RESULTS:BEGIN (filled from actual runs — see docs/evaluation.md for meaning) -->

| Metric | Value |
|--------|-------|
| backtest precision | **1.00** |
| backtest recall | **1.00** |
| median time-to-verify | ≈0 min (instant replay; pacing disabled) |
| load test throughput | ≈6 events/s¹ |
| p95 end-to-end latency | 266 ms |

¹ Single process, serial direct path, SQLite on a Windows 11 laptop
(`argus loadtest --rate 500 --duration 30`, 200 events, 0 errors). The
per-event cost is dominated by per-operation ORM session churn; horizontal
scale-out (Kafka partitions + Postgres, [ADR-0001]) and batched persistence
are the documented scaling paths, not yet exercised by this number.

Dataset: `al_haouz_2023` — 12 raw events (3 from the real USGS FDSN archive
for the 2023 M6.8 Morocco earthquake + labelled synthetic social/news/official
reconstructions including a hoax and noise), 1 ground-truth event. Gate:
precision ≥ 0.80, recall ≥ 0.60 — CI runs it weekly with `--strict`.

<!-- RESULTS:END -->

## CLI

```text
argus serve                      API + pipeline (memory bus / SQLite)
argus run                        pipeline only, no API
argus demo                       one synthetic scenario through the mesh
argus backtest --dataset al_haouz_2023
argus loadtest --rate 500 --duration 30
argus fetch-dataset --out eval/datasets/al_haouz_2023
argus init-db
```

## Repository layout

| Path | What |
|------|------|
| `src/argus/` | domain, bus, store, lake, ingestion, agents, verification, planning, alerts, api |
| `frontend/` | React + deck.gl/maplibre ops dashboard |
| `eval/` | dataset builder, replay scoring, CI gate |
| `docs/` | architecture, evaluation methodology, [ADRs](docs/adrs/) |
| `prometheus/`, `grafana/` | observability provisioning |

## Contributing

Offline tests, deterministic scoring paths, honest docs — see
[CONTRIBUTING.md](CONTRIBUTING.md). LLM keys are optional everywhere; Claude
never sets scores or statuses ([ADR-0004]).

## License

Apache-2.0.

[ADR-0001]: docs/adrs/0001-graceful-degradation.md
[ADR-0002]: docs/adrs/0002-deterministic-claim-ids.md
[ADR-0003]: docs/adrs/0003-noisy-or-consensus.md
[ADR-0004]: docs/adrs/0004-llm-optional-enrichment.md
[ADR-0006]: docs/adrs/0006-ema-trust.md
[ADR-0010]: docs/adrs/0010-transition-discipline.md
