# ADR-0009: Outlet tiering for news-source confidence

Date: 2026-08 · Status: accepted

## Context

News RSS is cheap coverage, but outlets differ wildly in editorial standards,
and syndication means one wire story can appear in dozens of feeds — fake
corroboration that would defeat naive multi-source counting.

## Decision

Static tier table mapping outlet domain → prior confidence:

| Tier | Examples | Prior |
|------|----------|-------|
| Wire services | reuters.com, apnews.com | 0.85 |
| Major outlets | bbc.co.uk, aljazeera.com | 0.72 |
| Unknown / unlisted | * | 0.55 |

Confidence is further shaped by headline specificity (named place + hazard
keyword beats vague wording). Syndication is bounded by the near-duplicate
filter (ADR-0003 note): near-identical headlines collapse into one observation
with a corroboration count rather than N independent votes.

## Consequences

- Deterministic and auditable; the table is data, editable without code.
- Deliberately conservative: an unknown outlet can corroborate but cannot, by
  itself or in unknown-only company, push a claim to verified.
- Known limitation: a static table ages. Revisit if ARGUS grows a feedback
  loop from human review outcomes back into outlet weights (mirrors agent
  trust, ADR-0006).
