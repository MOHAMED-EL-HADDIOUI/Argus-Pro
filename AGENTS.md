# ARGUS

Open-source multi-agent crisis intelligence platform: multi-modal ingestion, perception agents, and a Byzantine-consensus-inspired verification mesh. Python 3.12 backend (`src/` layout), FastAPI API, React frontend (`frontend/`). See `docs/architecture.md`, `docs/adrs/`, and `CONTRIBUTING.md`.

## Dev environment

- `make install` — create `.venv` and install `-e .[dev]`. On Windows the venv python is `.venv/Scripts/python`; on POSIX override with `PY=python3`.
- `make dev-install` — scripted dev setup via `scripts/dev_install.py`.
- Config is env-driven via pydantic-settings: prefix `ARGUS_`, optional `.env` (see `.env.example`). Defaults run zero-dependency (in-memory bus + SQLite); Kafka/Postgres/Qdrant/MinIO are optional extras selected by env.
- Frontend: `cd frontend && npm install && npm run dev` (Vite, http://localhost:5173, proxies :8000).

## Build & test

- `make test` — pytest offline, no services or keys needed (`$(PY) -m pytest tests -q`).
- `make lint` / `make format` — ruff check/fix+format over `src tests eval scripts` (line length 100).
- `make ci` — local parity with `.github/workflows/ci.yml`: lint + coverage run + `coverage json` + crap_score gauntlet (threshold 8) + dependency rules check + strict backtest gate. Run this before claiming done; plain `pytest` is not sufficient for a change to pass CI.
- `make backtest` — Al Haouz eval backtest; `--strict` fails if precision/recall drop below `eval/datasets` thresholds.
- `make demo`, `make serve` (uvicorn on :8000), `make init-db`, `make loadtest`, `make compose-up/down` (full stack: Redpanda, Postgres/TimescaleDB, Qdrant, MinIO, Prometheus, Grafana :3001).

## Conventions

- Type hints everywhere; async I/O end to end; no blocking calls inside the pipeline.
- Tests are strictly offline — record HTTP fixtures under `tests/fixtures/` instead of calling live APIs. No LLM keys in tests.
- Deterministic scoring paths: claim IDs, consensus scores, planner priorities are pure functions — no hidden state or wall-clock dependencies there.
- Module import rules are enforced by `scripts/check_deps.py --rules rules.json`: each module has an explicit `may_import` allowlist (e.g. `argus.domain` imports nothing). New imports across module boundaries must be added to `rules.json` or `make ci` fails.
- Graceful degradation ([ADR-0001]): every infrastructure boundary needs a zero-dependency default implementation.
- The LLM never decides ([ADR-0004]): Claude may summarise/draft rationale only; scores, statuses, priorities come from deterministic code.

## Pitfalls

- The eval gate is sacred: lowering Al Haouz backtest precision/recall below `thresholds.json` fails CI. Improve the extractor or justify a threshold change in the PR.
- `coverage.json` and `.claude/skills/code-quality-gauntlet/` scripts are consumed by `make ci` — don't hand-edit generated coverage artifacts.
- `make clean` deletes `data/` (SQLite store + data lake) — don't run it casually.
- Mutation testing (`make ci-mutation`) is slow and per-module; run only the relevant module when iterating.
