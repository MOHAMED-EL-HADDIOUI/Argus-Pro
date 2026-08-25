# ADR-0005: Redpanda as the Kafka-API broker

Date: 2026-08 · Status: accepted

## Context

The bus abstraction speaks the Kafka protocol for production. The choice of
broker is free; candidates were Apache Kafka, Redpanda, and skipping durable
transport entirely.

## Decision

Use **Redpanda** in docker-compose. The client remains `aiokafka` — any
Kafka-API broker works.

## Consequences

- Single static binary container, ~1/10 the memory of a JVM Kafka dev cluster,
  no ZooKeeper/KRaft ceremony — appropriate for a project whose compose file
  should boot on a laptop.
- Kafka protocol compatibility keeps the exit path open to MSK / Confluent /
  vanilla Kafka without application changes.
- Topics are declared with explicit names + DLQ convention (`<topic>.dlq`);
  consumer failures are routed to DLQ by the shared `run_consumer` wrapper so
  one poisoned event never stalls a partition.
