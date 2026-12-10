# Portfolio: hotel booking, P03-P28

One system, built in small steps; every folder P03-P28 of the repository is the project at the end of that practice. This page is the map: what was decided, what supports it, and what kind of evidence that is.

Kinds of evidence used throughout:

- **executed**: run locally on synthetic data, output kept in the doc (Linux, Python 3.13, PostgreSQL 16, Redis 7 unless a doc says otherwise);
- **test**: an automated test in the repository (98 at P25);
- **reference**: matched against the teacher's reference code (P03-P12c);
- **calculation**: arithmetic on labelled assumptions;
- **source**: an outside document, cited;
- **model**: a design argument, not run.

## Scope and language

| Artifact | Where |
|---|---|
| Requirements | docs/requirements.md |
| Bounded contexts and glossary | docs/contexts.md |
| Quality scenarios S1-S7 | docs/quality-scenarios.md |
| Architecture specification (C4, connectors, traceability) | docs/architecture-spec.md |
| Diagrams | docs/diagrams.drawio (pages from P03 to P13) |
| Contract | docs/openapi.yaml 2.0.0; docs/contracts/ |

## Decisions

| ADR | Decision | Evidence | Kind |
|---|---|---|---|
| 001 | modular monolith | import-linter contracts (F2) | test |
| 002 | cache-aside for search | cache-experiment.md | executed |
| 003 | exclusion constraint against double booking | interleaving.md, P09 race | executed, test |
| 004 | bounded queue for emails (superseded by the outbox) | queue-trace.md | executed |
| 005 | Idempotency-Key | retry-trace.md | executed, test |
| 006 | read replica, read-your-writes | replica-lag.md | executed |
| 007 | two-phase commit (superseded) | two-databases.md, two-phase-cost.md | executed |
| 008 | sagas, and what stays in one database | saga-trace.md, outbox-trace.md | executed, reference |
| 009 | Notifications becomes a service | service-boundaries.md, scorecard.md | executed, model |
| 010 | extract behind a gate | extraction-trace.md | executed |
| 011 | bounded retries, dead letters | delivery-trace.md | executed, test |
| 012 | Redis Streams, not Kafka (yet) | partition-offset-trace.md | executed (Kafka simulated) |
| 013 | guards around the card company | resilience-trace.md | executed, test |
| 014 | storage per context | event-store-trace.md | executed, test |
| 015 | manage token | threat-model.md, migration-runbook.md | executed, test |

## One rule, traced: a room is never sold twice for the same night

| Step | Artifact | Kind |
|---|---|---|
| Requirement | requirements.md; quality scenario S2 | - |
| First design | P04-P06: BookingService checks for an overlap before saving | test |
| The race that breaks it | interleaving.md: two requests pass the check before either saves | executed (P09 race) |
| Decision | ADR-003: the exclusion constraint reservations_no_overlap in PostgreSQL | reference, executed |
| Kept through the saga | ADR-008: a Pending reservation holds the room too (WHERE status IN Pending, Confirmed) | executed: saga-trace.md, Step 4 |
| Kept through recovery | crash-windows.md: W1-W3 never leave two holders | executed |
| Watched | fitness function F1 (fitness-functions.md) on every change | test |
| Shown | the defense scenario "final room" (P28, docs/defense-scenarios.md) | executed |
| Limitation | the rule is enforced in one PostgreSQL; a second hotel database (sharding) would need it again | model |

## Experiments and measurements

replica-lag.md, two-phase-cost.md, resilience-trace.md, telemetry-experiment.md, carbon-report.md (calculation) - each names its environment and what it does not show.

## Known limitations (also in the roadmap)

- S4 half met: reads of another guest's reservation are not refused (T2).
- No BookingCancelled event: the occupancy projection keeps cancelled nights.
- The email can go out twice in crash window W5; a lost broker disk loses unread notes (W7).
- Kafka and RabbitMQ were not run; their behaviour is mapped, not measured.
- All measurements are from one machine with synthetic data: none is a capacity or production claim.
