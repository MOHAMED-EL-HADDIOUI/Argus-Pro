# ARGUS — Three-Pick Execution Plan

Status: DONE (all gates green — `make ci` verified locally)

## Pick 1 — Wow demo + scripted crisis scenario + proof trail

- [x] P1.1 Wire scenario runner into `argus demo` (full scripted crisis: earthquake + hoax + lone signal)
- [x] P1.2 Add `argus scenario <name>` CLI subcommand for individual scripted runs
- [x] P1.3 Add `argus scenario-all` (all three scenarios in one shot, write docs/demo/output.md)
- [x] P1.4 Make the demo deterministically evidence-trace (include trust-after, critic flags, span trace)
- [x] P1.5 Add docs/demo.md with the exact commands + a real recorded output trace
- [x] P1.6 Update README "Live Demo" anchor to link to docs/demo.md
- [x] P1.7 Tests: test_scenario_cli.py + test_scenario_outputs.py — landed as `tests/test_scenario.py` (verdict matrix + CLI single/all/unknown-name)

## Pick 2 — Real ingest adapters + ingestion-status doc

- [x] P2.1 Add ingestion-status.md documenting each source (endpoint, auth, last-tested, fallback, latency)
- [x] P2.2 Mastodon connector: multi-instance fallback chain + RSS-bridge last resort on 429 (`ARGUS_INGEST_MASTODON_INSTANCES`)
- [x] P2.3 Add a 'live' mode to the scenario runner that wires real connectors when keys are present
- [x] P2.4 Add `ARGUS_INGEST_LIVE_SOURCES` allow-list env wiring (empty = all configured sources run)
- [x] P2.5 Add tests for the status doc and live-mode detection

## Pick 3 — Frontend production polish

- [x] P3.1 Add a public-facing Claim Evidence Trail page (/claims/:id) that shows observations, critic flags, trust, span traces
- [x] P3.2 Add routing via react-router-dom
- [x] P3.3 Live claim stream indicator (visible WS connection state) — ConnState chip (live → degraded REST polling → stale)
- [x] P3.4 Trust trajectory mini-chart per agent (sparkline)
- [x] P3.5 Polish: better empty states, "what to look at first" walkthrough banner
- [x] P3.6 Tests: routing + claim page tests (vitest: 27 tests / 8 files green)

## Cross-cutting

- [x] Final: `make ci` green (verified: ruff clean · 224 tests · CRAP 0/384 >8 · deps clean · strict backtest P/R 1.0, gate_passed)
- [x] Final: `cd frontend && npm test && npm run build` (27/27 vitest, tsc -b + vite build clean)
