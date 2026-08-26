.PHONY: install dev-install lint format test frontend-test dataset backtest loadtest demo serve init-db frontend-install frontend-dev frontend-build compose-up compose-down clean

PY ?= .venv/Scripts/python   # Windows venv path; override with PY=python3 elsewhere

install:
	python -m venv .venv && .venv/Scripts/python -m pip install -e .[dev]

dev-install:
	$(PY) scripts/dev_install.py dev

lint:
	$(PY) -m ruff check src tests eval scripts

format:
	$(PY) -m ruff check --fix src tests eval scripts && $(PY) -m ruff format src tests eval scripts

test:
	$(PY) -m pytest tests -q

dataset:
	$(PY) -m eval.datasets.build_al_haouz

backtest:
	$(PY) -m eval.backtest_runner al_haouz_2023

# ── CI parity — mirrors .github/workflows/ci.yml locally ─────────
ci:
	$(PY) -m ruff check src tests eval scripts
	$(PY) -m coverage run -m pytest tests -q
	$(PY) -m coverage json -o coverage.json
	$(PY) .claude/skills/code-quality-gauntlet/scripts/crap_score.py src/argus --coverage coverage.json --threshold 8
	$(PY) .claude/skills/code-quality-gauntlet/scripts/check_deps.py --rules rules.json
	$(PY) -m eval.backtest_runner al_haouz_2023 --strict

ci-mutation:
	@echo "== geohash =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/domain/geohash.py --test-cmd "$(PY) -m pytest tests/test_geohash.py tests/test_ids.py -q"
	@echo "== models =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/domain/models.py --test-cmd "$(PY) -m pytest tests/test_geohash.py tests/test_ids.py tests/test_mesh.py tests/test_store.py -q"
	@echo "== alerts =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/alerts --test-cmd "$(PY) -m pytest tests/test_alerts.py tests/test_url_guard.py -q"
	@echo "== vectors =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/vectors --test-cmd "$(PY) -m pytest tests/test_dedup.py tests/test_optional_backends.py -q"
	@echo "== store =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/store --test-cmd "$(PY) -m pytest tests/test_store.py tests/test_alerts.py -q"
	@echo "== mesh =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/verification/mesh.py --test-cmd "$(PY) -m pytest tests/test_mesh.py -q"
	@echo "== verification =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/verification --test-cmd "$(PY) -m pytest tests/test_consensus.py tests/test_critic.py tests/test_trust.py -q"
	@echo "== agents =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/agents --test-cmd "$(PY) -m pytest tests/test_agents.py -q"
	@echo "== planning =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/planning --test-cmd "$(PY) -m pytest tests/test_planning.py -q"
	@echo "== pipeline =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/pipeline.py --test-cmd "$(PY) -m pytest tests/test_live.py -q"
	@echo "== bus =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/bus --test-cmd "$(PY) -m pytest tests/test_bus.py tests/test_live.py -q"
	@echo "== api =="; $(PY) .claude/skills/code-quality-gauntlet/scripts/mutation_test.py src/argus/api --test-cmd "$(PY) -m pytest tests/test_api.py -q"

loadtest:
	$(PY) -m argus.cli loadtest --rate 500 --duration 30

demo:
	$(PY) -m argus.cli demo

serve:
	$(PY) -m uvicorn --factory argus.api.main:create_app --reload --port 8000

init-db:
	$(PY) -m argus.cli init-db

frontend-install:
	cd frontend && npm install

frontend-test:
	cd frontend && npm test

frontend-dev:
	cd frontend && npm run dev

frontend-build:
	cd frontend && npm run build

compose-up:
	docker compose up -d --build

compose-down:
	docker compose down -v

clean:
	rm -rf data .pytest_cache .ruff_cache frontend/dist
