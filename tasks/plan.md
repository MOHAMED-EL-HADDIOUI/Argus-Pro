# ARGUS — Three-Pick Roadmap

> Superseded by [`tasks/todo.md`](todo.md) — the execution plan tracks what was actually shipped (the scope below drafted a few items that were later trimmed, e.g. `GET /ingestion/status` and `GET /agents/{id}/trust/timeline` were not built; `docs/ingestion-status.md` and session-history sparklines cover those needs instead).

## Overview
Execute the three highest-leverage improvements for the ARGUS project end-to-end:
1. **Wow Demo** — scripted end-to-end crisis scenario + public proof trail
2. **Real Ingest Adapters** — audit and harden live data flow
3. **Production Polish** — frontend UI improvements (map upgrade, claim evidence trail UX, design tokens)

## Phases

### Phase 1 — Pick 1: Wow Demo (Priority)
- [x] Plan + audit current state (DONE)
- [ ] P1.1: Add `argus scenario` CLI command — scripted Al Haouz earthquake with all 6 modalities, prints observed decisions + verdict
- [ ] P1.2: Add evidence-trail export — `GET /claims/{id}/evidence.json` returning public-proof-trail JSON
- [ ] P1.3: Add `docs/demo.md` walkthrough with copy-paste commands
- [ ] P1.4: Add `make demo-full` orchestrator target

### Phase 2 — Pick 2: Real Ingest Adapters
- [ ] P2.1: Audit each connector, write `docs/ingestion-status.md` per-source
- [ ] P2.2: Harden Mastodon connector — add rate-limit handling + sample hashtags for crisis
- [ ] P2.3: Add an evidence-based test using fixtures for each connector
- [ ] P2.4: Add ingestion-status endpoint `GET /ingestion/status`

### Phase 3 — Pick 3: Frontend Production Polish
- [ ] P3.1: Add ClaimEvidenceTrail React component (the unique public proof trail)
- [ ] P3.2: Wire ClaimDrawer to show observations, critic flags, trust trajectory, traces
- [ ] P3.3: Add `GET /agents/{id}/trust/timeline` for trust history
- [ ] P3.4: Improve map UX — heatmap toggle, severity legend
- [ ] P3.5: Add "demo banner" so visitors understand they're seeing the live API
- [ ] P3.6: Final polish — better empty states, error UX

### Checkpoints
- After each task: tests pass (`make test`)
- After each pick: relevant docs updated, lint clean (`make lint`)
- Final: `make ci` clean

## Risks
- Touching CLI commands can break `make ci` — keep them additive
- Frontend tests use vitest/jsdom; map needs to be testable
- Don't lower eval thresholds (sacred per AGENTS.md)

## Files Likely Touched (estimate)
- `src/argus/cli.py` (P1)
- `src/argus/api/routers/claims.py` (P1, P2, P3)
- `src/argus/api/routers/ingestion.py` (P2, new)
- `src/argus/verification/mesh.py` (P1)
- `src/argus/ingestion/connectors/*.py` (P2)
- `frontend/src/components/ClaimEvidenceTrail.tsx` (P3, new)
- `frontend/src/api.ts` (P3)
- `frontend/src/types.ts` (P3)
- `docs/demo.md`, `docs/ingestion-status.md` (new)
- `Makefile` (P1, P2, P3)
