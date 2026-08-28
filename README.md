<p align="center">
  <a href="https://github.com/MOHAMED-EL-HADDIOUI/Argus-Pro">
    <img src="assets/logo.svg" width="220" alt="ARGUS Logo" />
  </a>
</p>

<h1 align="center">ARGUS — Crisis Intelligence, Verified</h1>

<p align="center">
  <em>From noisy signals to evidenced, actionable claims — with a public proof trail.</em><br/>
  <strong>Seismic · Weather · Satellite · Social · News · Official</strong> → <strong>Perceive → Verify → Plan → Act</strong>
</p>

<p align="center">
  <a href="https://github.com/MOHAMED-EL-HADDIOUI/Argus-Pro"><img src="https://img.shields.io/badge/github-Argus--Pro-0F172A?style=for-the-badge&logo=github" alt="GitHub"/></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12"/></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"/></a>
  <a href="https://react.dev/"><img src="https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=000" alt="React"/></a>
  <img src="https://img.shields.io/badge/license-MIT-10B981?style=for-the-badge" alt="License MIT"/>
  <img src="https://img.shields.io/badge/coverage-strict-38BDF8?style=for-the-badge" alt="Coverage"/>
</p>

<p align="center">
  <a href="#-quickstart-zero-services">Quickstart</a> •
  <a href="#-live-demo">Live Demo</a> •
  <a href="#-how-verification-works">Verification</a> •
  <a href="#-architecture">Architecture</a> •
  <a href="#-evaluation">Evaluation</a> •
  <a href="docs/architecture.md">Docs</a> •
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

---

### ✨ Why ARGUS is different

> **ARGUS doesn't publish what a single feed says.** A claim verifies only when *independent modalities* corroborate under **noisy-OR consensus**, survive an **adversarial critic** pass, and come from **agents with earned trust**. Everything else goes to a human review queue — with full evidence exposed.

| | Traditional feed | **ARGUS** |
|---|---|---|
| **Signal** | One source → publish | 6 sources → cross-check |
| **Trust** | Static | Per-(agent, claim_type) **EMA** that fades bad actors automatically |
| **Evidence** | Opaque | Public trail: observations · critic flags · trace spans · reviews · alerts |
| **Failure mode** | Hallucinates | **Fail-closed** — uncertain claims escalate, never auto-verify |

```
ingest ──► perceive ──► verify ──► plan ──► act
6 sources   6 agents    noisy-OR   ranking   API + live map
            structured  + critic   + spread  + signed alerts
            confidence  + EMA trust simulation
```

---

### 🧠 How verification works

Every decision is deterministic and auditable at `GET /claims/{id}`:

| Step | Rule | Code |
|------|------|------|
| **1 · Identity** | `sha256(type | geohash5 | 15min-bucket)[:16]` — independent observations of the same event **merge** | `src/argus/domain/ids.py` |
| **2 · Consensus** | `score = 1 − Π(1 − trust·confidence)` · needs **≥ 0.70** + **≥ 2 modalities** | `src/argus/verification/consensus.py` |
| **3 · Escalation** | Scores in `[0.55, 0.70)` or contradicted high scorers → **human review** | [ADR-0003](docs/adrs/0003-noisy-or-consensus.md) |
| **4 · Critic** | Penalises `flood↔fire` contradictions, negation ("no flooding", "hoax"), speculation-only | `src/argus/verification/critic.py` |
| **5 · Trust** | Per-agent EMA decays unreliable sources out of consensus | [ADR-0006](docs/adrs/0006-ema-trust.md) |
| **6 · One decision** | Only the **first** status change books trust / metrics / alerts | [ADR-0010](docs/adrs/0010-transition-discipline.md) |

---

### 🏗️ Architecture

<p align="center">
  <img src="argus_architecture.png" width="720" alt="ARGUS pipeline: ingestion → perception agents → verification mesh → planning & alerts" />
</p>

```
┌─────────────────────────────────────────────────────────────────┐
│ 1 · INGESTION MESH                                              │
│   USGS · GDACS · NASA FIRMS · OpenWeather · Mastodon · News RSS │
│   circuit breakers + retry/backoff → event bus → Parquet lake   │
└──────────────┬──────────────────────────────────────────────────┘
               │ topics: raw.{seismic,weather,satellite,social,news}
┌──────────────▼──────────────────────────────────────────────────┐
│ 2 · PERCEPTION AGENTS (one per modality)                        │
│   raw → structured Observation {type, loc, confidence, severity}│
│   near-dup collapse (TF-IDF / Qdrant) · LLM enrichment optional │
└──────────────┬──────────────────────────────────────────────────┘
               │ topic: observations
┌──────────────▼──────────────────────────────────────────────────┐
│ 3 · VERIFICATION MESH  ◄── the differentiator                  │
│   claim_id → merge → noisy-OR over trust·confidence → critic  │
│   → verified | pending | escalated→human | rejected            │
│   adaptive EMA trust per (agent, claim_type)                    │
└──────────────┬──────────────────────────────────────────────────┘
               │ topics: claims.{verified,pending,escalated,rejected}
┌──────────────▼──────────────────────────────────────────────────┐
│ 4 · PLANNING & SIMULATION                                       │
│   deterministic ranking · asset assignment · spread simulation  │
└──────────────┬──────────────────────────────────────────────────┘
┌──────────────▼──────────────────────────────────────────────────┐
│ 5 · ACTION & INTERFACE                                          │
│   FastAPI + WebSocket · React/deck.gl live map · signed alerts │
│   Prometheus · Grafana                                          │
└─────────────────────────────────────────────────────────────────┘
```

> Every infra boundary **degrades gracefully** — same code runs on `memory bus + SQLite` (laptop) or `Kafka + Postgres` (prod). See [ADR-0001](docs/adrs/0001-graceful-degradation.md) and [.env.example](.env.example).

---

### 🚀 Quickstart (zero services)

```bash
# 1 · env
python -m venv .venv
.venv/Scripts/pip install -e .          # POSIX: .venv/bin/pip

# 2 · run the full mesh on synthetic Al Haouz data — no keys, no Docker
argus demo                              # → 24 events → observations → claims

# 3 · serve API + dashboard
argus init-db
uvicorn --factory argus.api.main:create_app --port 8000  # or: argus serve
cd frontend && npm install && npm run dev                # http://localhost:5173
```

| Endpoint | URL |
|----------|-----|
| 📚 API docs (OpenAPI) | http://localhost:8000/docs |
| 🗺️ Live map + review queue | http://localhost:5173 |
| 🧾 Claim evidence trail | http://localhost:5173/claims/{claim_id} |
| 📡 WebSocket feed | `ws://localhost:8000/stream` |
| 📈 Metrics | http://localhost:8000/metrics |

The dashboard ships with a first-run walkthrough banner, a live-stream indicator (WebSocket → degraded REST polling → stale), and per-agent trust sparklines on the Agents tab.

<details>
<summary><strong>🐳 Full stack (one command)</strong></summary>

```bash
docker compose up -d   # Redpanda · Postgres/TimescaleDB · Qdrant · MinIO
                       # Prometheus · Grafana http://localhost:3001 · argus-api
```

Selection is env-driven — `ARGUS_BUS_BACKEND`, `ARGUS_STORE_URL`, `ARGUS_VECTOR_BACKEND`, `ARGUS_LAKE_URL`. Defaults work offline; compose just swaps them.

</details>

---

### 🎬 Live Demo

Three scripted end-to-end scenarios, zero keys, zero network — each prints a verdict and exits non-zero on failure:

```bash
argus scenario-all        # → docs/demo/output.md
```

| Scenario | Result | Why it matters |
|----------|:------:|----------------|
| `earthquake` | ✅ 2 verified | multi-modality corroboration (seismic + social + news + official) verifies the cluster; the seismic-only hold correctly stays pending |
| `hoax_flood` | ✅ 1 escalated | rumours auto-verify, then an official **denial** merges in → critic flags `negation_evidence`, score 0.96 → 0.58 → **escalated to a human**, never silently verified |
| `lone_signal` | ✅ all pending | a single eyewitness post is held — lonely claims never verify regardless of confidence |

Full recorded trace in [`docs/demo.md`](docs/demo.md); per-claim proof via `GET /claims/{id}/evidence` — the same trail renders in the dashboard at `/claims/{claim_id}`.

---

### 🔐 API security posture

**Read-open, write-closed** — dashboard reads need no auth; writes are fail-closed:

- `GET /claims` `/agents` `/health` + WebSocket → **open**
- `POST /claims/{id}/review` `/alerts/subscribe` → **503** unless `ARGUS_API_TOKEN` (header `X-API-Token`) or `ARGUS_ALLOW_OPEN_WRITES=1` (dev only)
- Webhook URLs validated against **SSRF egress guard** at subscribe time **and** before every dispatch (scheme allowlist, no creds, DNS must resolve outside private/link-local/metadata)
- Grafana requires admin login; Postgres/MinIO/Qdrant ports not published to host

---

### 📊 Evaluation — the honest part

CI replays a labelled dataset through the *full* pipeline and **fails on regression**:

- **Dataset `al_haouz_2023`**: *real* USGS seismicity for the 2023 M6.8 Morocco quake + labelled synthetic social/news/official streams (hoaxes & noise included). See [`eval/datasets/al_haouz_2023/README.md`](eval/datasets/al_haouz_2023/README.md) and [`docs/evaluation.md`](docs/evaluation.md).

```bash
python -m eval.datasets.build_al_haouz        # fetch real USGS (~network)
python -m eval.backtest_runner al_haouz_2023 --strict
```

<!-- RESULTS:BEGIN (filled from actual runs — see docs/evaluation.md for meaning) -->

| Metric | Value |
|--------|-------|
| backtest precision | **1.00** |
| backtest recall | **1.00** |
| median time-to-verify | ≈0 min (instant replay; pacing disabled) |
| load test throughput | ≈6 events/s¹ |
| p95 end-to-end latency | 266 ms |

¹ Single process, serial direct path, SQLite on a Windows 11 laptop (`argus loadtest --rate 500 --duration 30`, 200 events, 0 errors). Per-event cost is dominated by per-operation ORM session churn; horizontal scale-out (Kafka partitions + Postgres, [ADR-0001]) and batched persistence are the documented scaling paths, not yet exercised by this number.

Dataset: `al_haouz_2023` — 12 raw events (3 from the real USGS FDSN archive for the 2023 M6.8 Morocco earthquake + labelled synthetic social/news/official reconstructions including a hoax and noise), 1 ground-truth event. Gate: precision ≥ 0.80, recall ≥ 0.60 — CI runs it weekly with `--strict`.

<!-- RESULTS:END -->

---

### 🛠️ CLI

```text
argus serve                        API + pipeline (memory bus / SQLite)
argus run                          pipeline only, no API
argus demo                         one synthetic scenario through the mesh
argus scenario <name>              scripted scenario (earthquake | hoax_flood | lone_signal)
argus scenario-all                 all scenarios → verdict report docs/demo/output.md
argus backtest --dataset al_haouz_2023
argus loadtest --rate 500 --duration 30
argus fetch-dataset --out eval/datasets/al_haouz_2023
argus init-db                      create DB schema (or: alembic upgrade head)
```

---

### 🗂️ Repository layout

| Path | What |
|------|------|
| `src/argus/` | `domain` `bus` `store` `lake` `ingestion` `agents` `verification` `planning` `alerts` `api` |
| `assets/logo.svg` | Brand mark (this README's hero) |
| `argus_architecture.png` | Pipeline diagram |
| `frontend/` | React + deck.gl/maplibre ops dashboard |
| `eval/` | Dataset builder, replay scoring, CI gate |
| `docs/` | Architecture, evaluation methodology, [ingestion status](docs/ingestion-status.md), [ADRs](docs/adrs/) |
| `prometheus/`, `grafana/` | Observability provisioning |

---

### 🤝 Contributing

Offline tests, deterministic scoring, honest docs — see [CONTRIBUTING.md](CONTRIBUTING.md).

- Tests must pass offline: `pytest tests -q` (224 tests, no services, fixtures under `tests/fixtures/`)
- `ruff check src tests eval scripts` clean, Python 3.12, `from __future__ import annotations`
- `make ci` must be green (ruff + coverage + CRAP ≤ 8 + deps + strict backtest) — plain `pytest` is not enough
- LLM keys optional everywhere; Claude never sets scores or statuses ([ADR-0004](docs/adrs/0004-llm-optional-enrichment.md))

---

### 👤 Author

Built and maintained by **Mohamed El Haddioui** — crisis intelligence, multi-agent systems & geospatial verification.

<p align="left">
  <a href="https://github.com/MOHAMED-EL-HADDIOUI/Argus-Pro"><img src="https://img.shields.io/badge/GitHub-Argus--Pro-181717?style=for-the-badge&logo=github" alt="GitHub Repo"/></a>
  <a href="https://www.linkedin.com/in/mohamed-el-haddioui-ba8ba8170/"><img src="https://img.shields.io/badge/LinkedIn-Mohamed_El_Haddioui-0A66C2?style=for-the-badge&logo=linkedin" alt="LinkedIn"/></a>
  <a href="mailto:mohamedelhaddioui99@gmail.com"><img src="https://img.shields.io/badge/Email-mohamedelhaddioui99@gmail.com-EA4335?style=for-the-badge&logo=gmail&logoColor=white" alt="Email"/></a>
  <a href="https://mohamedelhaddioui.netlify.app/"><img src="https://img.shields.io/badge/Portfolio-mohamedelhaddioui.netlify.app-00C7B7?style=for-the-badge&logo=netlify&logoColor=white" alt="Portfolio"/></a>
</p>

- 🌐 **Repository:** https://github.com/MOHAMED-EL-HADDIOUI/Argus-Pro.git
- 💼 **LinkedIn:** https://www.linkedin.com/in/mohamed-el-haddioui-ba8ba8170/
- 📧 **Email:** mohamedelhaddioui99@gmail.com
- 🚀 **Portfolio:** https://mohamedelhaddioui.netlify.app/

> Open to collaboration on crisis tech, verification meshes & geospatial intelligence. Feel free to open an issue or reach out directly.

---

### 📄 License

MIT — see [LICENSE](LICENSE). Apache-2.0 text in README history preserved in git.

[ADR-0001]: docs/adrs/0001-graceful-degradation.md
[ADR-0002]: docs/adrs/0002-deterministic-claim-ids.md
[ADR-0003]: docs/adrs/0003-noisy-or-consensus.md
[ADR-0004]: docs/adrs/0004-llm-optional-enrichment.md
[ADR-0006]: docs/adrs/0006-ema-trust.md
[ADR-0010]: docs/adrs/0010-transition-discipline.md
