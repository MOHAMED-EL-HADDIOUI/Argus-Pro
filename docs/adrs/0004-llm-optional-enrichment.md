# ADR-0004: LLM as optional enrichment, never a pipeline dependency

Date: 2026-08 · Status: accepted

## Context

LLMs can improve extraction (messy social text → structured claim) and
summarisation. But an LLM call in the critical path makes the system slower,
non-deterministic, cost-incurring, and untestable offline — and unusable during
the exact network outages that accompany real crises.

## Decision

Deterministic extractors are the **only** required path. Claude
(`claude-sonnet-5`, `ANTHROPIC_API_KEY`) is consulted opportunistically:

- **Extraction**: deterministic regex/keyword extraction always produces the
  observation first; LLM output may add detail but cannot lower confidence.
- **Summaries / plan rationale**: LLM writes prose only. It never sets scores,
  statuses, priorities, or coordinates.
- Absent or failing API ⇒ silent fallback, logged once.

## Consequences

- Full offline operation; CI never needs keys.
- Replay determinism is preserved for scoring decisions.
- The eval gate measures the deterministic core — honest numbers that do not
  silently depend on a third-party model's mood.
