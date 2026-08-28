"""Prometheus metrics — the observability contract for the whole pipeline."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

EVENTS_INGESTED = Counter(
    "argus_events_ingested_total", "Raw events ingested per source topic", ["topic", "source"]
)
OBSERVATIONS_EMITTED = Counter(
    "argus_observations_total", "Structured observations emitted per agent", ["agent", "modality"]
)
CLAIMS_STATUS = Counter(
    "argus_claims_status_total", "Claim status transitions", ["status", "claim_type"]
)
DLQ_MESSAGES = Counter("argus_dlq_total", "Messages routed to a dead-letter topic", ["topic"])
VERIFICATION_LATENCY = Histogram(
    "argus_verification_latency_seconds",
    "First raw signal -> verified decision",
    buckets=(1, 5, 10, 30, 60, 120, 300, 600, 1800, 3600),
)
CONSENSUS_SCORE = Histogram(
    "argus_consensus_score",
    "Distribution of consensus scores at decision time",
    buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.55, 0.6, 0.7, 0.8, 0.9, 1.0),
)
AGENT_TRUST = Gauge("argus_agent_trust", "Current trust score", ["agent", "claim_type"])
BUS_PUBLISHED = Counter("argus_bus_published_total", "Messages published per topic", ["topic"])
BUS_CONSUMED = Counter("argus_bus_consumed_total", "Messages consumed per topic", ["topic"])
ALERTS_DISPATCHED = Counter("argus_alerts_dispatched_total", "Alerts dispatched", ["channel"])
ALERT_FAILURES = Counter("argus_alert_failures_total", "Alert dispatch failures", ["channel"])
CONNECTOR_FAILURES = Counter(
    "argus_connector_failures_total", "Connector fetch failures", ["source"]
)
CIRCUIT_STATE = Gauge(
    "argus_connector_circuit_state",
    "Circuit breaker state per connector (0 closed 1 open)",
    ["source"],
)
INGEST_LAG = Gauge(
    "argus_ingest_lag_seconds", "Now minus event occurrence time at ingestion", ["source"]
)
WS_CONNECTIONS = Gauge("argus_ws_connections", "Active WebSocket dashboard connections")
TASK_RESTARTS = Counter(
    "argus_task_restarts_total", "Pipeline task restarts after unexpected failure", ["task"]
)
LLM_TOKENS = Counter("argus_llm_tokens_total", "LLM token usage (enrichment)", ["direction"])
LLM_FAILURES = Counter("argus_llm_failures_total", "LLM extraction failures/fallbacks")
