# Contributing to ARGUS

## Setup

```bash
python -m venv .venv
.venv/Scripts/pip install -e .[dev]     # Windows; use .venv/bin on POSIX
cp .env.example .env                    # optional — defaults work
pytest tests -q                         # must pass offline, no services needed
```

Frontend:

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173 (proxies :8000)
```

## Ground rules

1. **Tests are offline.** No network, no LLM keys, no services. Record HTTP
   fixtures under `tests/fixtures/` instead of calling live APIs.
2. **Determinism where it matters.** Claim IDs, consensus scores, planner
   priorities are pure functions. Don't add hidden state or wall-clock
   dependencies to scoring paths.
3. **The eval gate is sacred.** If your change lowers Al Haouz backtest
   precision/recall below the dataset's `thresholds.json`, the build fails.
   Improve the extractor or justify a threshold change in the PR.
4. **Graceful degradation.** Any new infrastructure boundary gets a
   zero-dependency default implementation ([ADR-0001]).
5. **LLM never decides.** Claude may summarise and draft rationale; scores,
   statuses and priorities come from deterministic code ([ADR-0004]).
6. **Honesty in docs.** Label simulated data as simulated; label heuristics as
   heuristic. No aspirational numbers.

## Style

- `ruff check src tests eval scripts` must be clean (line length 100).
- Python 3.12, type hints everywhere, `from __future__ import annotations`.
- Async I/O end to end; no blocking calls inside the pipeline.

## Quality gate (CI)

Every push runs `.github/workflows/ci.yml`, which enforces the
[code-quality gauntlet](.claude/skills/code-quality-gauntlet):

1. **ruff** — lint clean.
2. **CRAP score** — no function above complexity 8 at its *measured*
   coverage (`coverage json` → `crap_score.py --threshold 8`).
3. **Mutation testing** — zero surviving mutants per module; a survivor is
   an unasserted branch, so sharpen the test that should have caught it.
4. **Dependency boundaries** — `rules.json` layering holds.
5. **Strict backtest** — Al Haouz P/R gates pass.

Mirror it locally before pushing:

```bash
make ci            # ruff + coverage + CRAP + deps + strict backtest
make ci-mutation   # scoped mutation runs per module (~10 min)
```

If CI fails, fix the *specific* finding printed — not a general cleanup —
and rerun just that check.

## PR checklist

- [ ] `make ci` green (and `make ci-mutation` if you touched core modules)
- [ ] new behaviour covered by a test
- [ ] ADR written if you changed an architectural decision
- [ ] README/docs updated if user-facing

[ADR-0001]: docs/adrs/0001-graceful-degradation.md
[ADR-0004]: docs/adrs/0004-llm-optional-enrichment.md
