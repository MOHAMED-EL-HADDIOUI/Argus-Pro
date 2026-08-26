# ARGUS

Open-source multi-agent crisis intelligence platform: multi-modal ingestion, perception agents, Byzantine-consensus-inspired verification mesh. Python 3.12 backend (`src/` layout, `src/argus/`), FastAPI API (`src/argus/api/main.py:create_app`), React frontend (`frontend/`). See `docs/architecture.md`, `docs/adrs/`, `CONTRIBUTING.md`.

## Dev environment

- Python 3.12 required (`pyproject.toml:10`, `requires-python >=3.12`). `make install` creates `.venv` as `python -m venv .venv && .venv/Scripts/python -m pip install -e .[dev]` — Windows path baked in. Override `PY` for POSIX/other python: `make test PY=python3`.
- Config is env-driven via pydantic-settings, prefix `ARGUS_`, optional `.env` (see `.env.example`). `get_settings()` is `@lru_cache` (`src/argus/config.py:159`) — restart process after env changes. Defaults run zero-dep (in-memory bus `ARGUS_BUS_BACKEND=memory` + SQLite `sqlite+aiosqlite:///./data/argus.db` + local TF-IDF vectors + local Parquet lake); Kafka/Postgres/Qdrant/MinIO/S3 are opt-in.
- `Settings.data_dir` auto-creates `data/` on import. DB schema: `argus init-db` (app path) or `alembic upgrade head` (`alembic.ini:3`); existing DBs created before Alembic need one-time `.venv/Scripts/python -m alembic stamp b00001` (`.env.example:68`).
- Frontend: `cd frontend && npm install && npm run dev` — Vite on :5173 proxies `/api` → :8000 and `/stream` WebSocket → :8000 (`frontend/vite.config.ts:8`). No `opencode.json` in repo — this file is the sole instruction source.

## Build & test

- `make test` → `$(PY) -m pytest tests -q` (179 tests, `asyncio_mode = auto`, `pytest.ini_options` in `pyproject.toml:63`). Single test: `$(PY) -m pytest tests/test_mesh.py -q` or `-k test_name`. No services/keys needed; offline only.
- `make lint` / `make format` → `ruff check` / `ruff check --fix && ruff format` over `src tests eval scripts` (`ruff.line-length = 100`, `target-version = py312` in `pyproject.toml:73`).
- `make ci` is the local CI parity gate — mirrors `.github/workflows/ci.yml:27` exactly: `ruff` → `coverage run -m pytest` → `coverage json -o coverage.json` → `crap_score.py --threshold 8` → `check_deps.py --rules rules.json` → `eval.backtest_runner al_haouz_2023 --strict`. Run before claiming done; plain `pytest` is insufficient. Frontend CI is separate: `cd frontend && npm ci && npm test` (`vitest run`) && `npm run build` (`tsc -b && vite build`) — `ci.yml:99`.
- `make backtest` → `$(PY) -m eval.backtest_runner al_haouz_2023` (`eval/backtest_runner.py:99`); `--strict` fails if precision/recall < `eval/datasets/al_haouz_2023/thresholds.json` (defaults 0.80/0.60 when file missing). Both `backtest` and `loadtest` use an isolated temp SQLite+lake (`backtest_runner.py:125`, `src/argus/cli.py:137`) — do not run against dev `data/argus.db`.
- `make demo` / `make serve` (uvicorn factory on :8000) / `make init-db` / `make loadtest` / `make compose-up/down` (Redpanda, Postgres/TimescaleDB, Qdrant, MinIO, Prometheus, Grafana :3001).

## Architecture & module boundaries

- `src/` layout: `where = ["src"]` — import as `argus.*`. Wiring: `src/argus/pipeline.py:Pipeline` connects bus/store/lake/agents/verification/planning/alerts; API factory at `src/argus/api/main.py`.
- Module import allowlist enforced by `scripts/check_deps.py --rules rules.json` (`Makefile:32`, `ci.yml:42`). `argus.domain` imports nothing — keep pure. New cross-boundary imports must be added to `rules.json` or `make ci` fails. Key edges: `verification → {bus,config,domain,observability,store}`, `pipeline → everything`, `api → {alerts,bus,config,domain,observability,pipeline,store}`.
- Graceful degradation ([ADR-0001]): every infra boundary needs a zero-dep default (`bus/memory.py`, `vectors/dedup.py`, `store` SQLite). The LLM never decides ([ADR-0004]): `src/argus/agents/llm.py` may only summarise/draft rationale; scores/statuses/priorities are deterministic (`src/argus/verification/consensus.py`, `src/argus/domain/ids.py`).

## Conventions

- Type hints everywhere (`check_untyped_defs = true` in `pyproject.toml:85`); async I/O end-to-end; no blocking calls in pipeline.
- Tests strictly offline — record HTTP fixtures under `tests/fixtures/`; no LLM keys in tests (`CONTRIBUTING.md:20`). Deterministic scoring paths: claim IDs `sha256(type|geohash5|15min)[:16]`, consensus `1−Π(1−trust·confidence)`, planner priorities — no hidden state or wall-clock dependencies.
- Style: `from __future__ import annotations` per `CONTRIBUTING.md:38`; `ruff` select `E,F,I,UP,B,SIM,ASYNC` (`pyproject.toml:79`).

## Pitfalls

- Eval gates are sacred: `ci.yml:44` runs `--strict`; `eval-gate.yml:27` rebuilds Al Haouz from real USGS (`python -m eval.datasets.build_al_haouz` needs network) weekly + on dispatch. Lowering `thresholds.json` without justification fails review.
- `coverage.json` (gitignored, `.gitignore:13`) and `.claude/skills/code-quality-gauntlet/scripts/` are consumed by `make ci` — don't hand-edit coverage artifacts; regenerate via `coverage run` + `coverage json`.
- `make clean` deletes `data/` (SQLite + lake) and frontend `dist` (`Makefile:80`) — don't run casually.
- Mutation testing (`make ci-mutation`) is slow (~40 min timeout per matrix row in `ci.yml:97`); run scoped: `mutation_test.py src/argus/verification/mesh.py --test-cmd "… -q"` per `Makefile:41`.
- Alert/API writes are fail-closed: `POST /claims/{id}/review` and `/alerts/subscribe` return 503 unless `ARGUS_API_TOKEN` (header `X-API-Token`) or `ARGUS_ALLOW_OPEN_WRITES=1` (dev only) — see `src/argus/config.py:112`, `README.md:60`.
