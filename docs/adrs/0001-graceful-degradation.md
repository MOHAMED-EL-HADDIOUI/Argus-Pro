# ADR-0001: Graceful degradation over service dependency

Date: 2026-08 · Status: accepted

## Context

ARGUS's reference architecture includes Kafka, Postgres/TimescaleDB, Qdrant and
S3. Requiring all four before a single event can flow makes the project
unrunnable for contributors, untestable in CI without heavy service mocking,
and useless in the field (an offline emergency-ops laptop).

## Decision

Every infrastructure boundary is a **protocol with two implementations**:

| Boundary  | Zero-dependency default        | Production upgrade            |
|-----------|--------------------------------|-------------------------------|
| Event bus | `InMemoryEventBus` (asyncio)   | Kafka API (Redpanda)          |
| Claim DB  | SQLite + aiosqlite             | Postgres / TimescaleDB        |
| Data lake | local Parquet directory        | S3 / MinIO                    |
| Dedup     | local TF-IDF cosine index      | Qdrant                        |

Selection is environment-driven (`ARGUS_BUS_BACKEND=kafka`, …) with working
defaults. Optional extras (`pip install argus[kafka]`) keep the base install
light; imports are lazy so missing packages only fail when that backend is
actually selected.

## Consequences

- `argus serve` works on one laptop with no services — the demo path is the
  test path is the production path.
- Tests run offline and fast; no docker-compose needed for CI.
- In-memory bus trades durability for simplicity: acceptable, because claims
  (the source of truth) are persisted independently of transport.
