# Hotel booking: architecture specification (P21)

> P21 on the course site is a short brief: "assemble C4/UML views and a component/connector contract table; trace reliability, concurrency and polyglot choices to requirements and bounded contexts; model threats and demonstrate an authorization or privacy mitigation with expected and actual evidence". This is my specification of the hotel system as built up to P21.

## 1. Context (C4 level 1)

```mermaid
flowchart TB
    guest([Guest<br/>books, reads and changes her booking])
    desk([Front desk<br/>checks guests in and out; tablet works offline])
    manager([Manager<br/>reads occupancy])
    marketing([Marketing team<br/>changes the confirmation email])
    hotel[Hotel booking system]
    card[(Card company<br/>another company: charge, refund)]
    mail[(Mail server)]
    guest -->|HTTP JSON| hotel
    desk -->|HTTP JSON, events| hotel
    manager -->|HTTP JSON| hotel
    marketing -.->|releases| hotel
    hotel -->|charge / refund with a request id| card
    hotel -->|email| mail
```

## 2. Containers (C4 level 2)

```mermaid
flowchart LR
    subgraph booking[Booking team]
      app[Booking app<br/>FastAPI, port 5080]
      db[(hotel database<br/>PostgreSQL 5432)]
      replica[(replica<br/>PostgreSQL 5433)]
      cache[(search cache<br/>Redis 6379)]
    end
    subgraph shared[Shared]
      broker[[broker<br/>Redis Streams 6380]]
    end
    subgraph marketing[Marketing team]
      notify[Notification service]
      ndb[(notify-db 5435)]
    end
    subgraph reporting[Reporting team]
      report[Reporting service<br/>read side, port 5081]
      rdb[(report-db 5436)]
    end
    card[(Card company 5434)]
    app --> db
    app --> replica
    app --> cache
    db -. streaming .-> replica
    app -->|relay| broker
    app --> card
    broker -->|group email| notify --> ndb
    broker -->|group reporting| report --> rdb
```

## 3. Components of the booking app (C4 level 3)

| Component | Code | Responsibility | Talks to |
|---|---|---|---|
| HTTP API | hotel_booking/api.py | validation, problem+json, cache-aside, tokens, rate limit | everything below |
| Read router | api_reads.py | replica or primary, read-your-writes cookie | replica, db |
| Booking saga | api_saga.py | hold, charge, confirm; compensation; recovery at start | Reservations, Payments, saga_runs |
| Guards | api_resilience.py | deadline, retry budget, breaker, bulkhead, token bucket | card company |
| Tokens | api_tokens.py | manage token: issue, verify, rotate | - |
| Rooms | rooms/ | the catalogue, which rooms are in service | db |
| Reservations | reservations/ | the booking rule, idempotency keys, special request versions | db |
| Payments | payments/ | the card company's two calls | card company |
| Notifications | notifications/ | outbox, relay, broker, email service, dead letters | db, broker, mail |
| Reporting | reporting/ | the nights projection | report-db |
| Stays | stays/ | the front desk's event store | db (stay_events) |

import-linter keeps three of these rules (pyproject.toml): modules use only each other's public contracts.

## 4. Connector contracts

| Connector | From - to | Protocol | Contract | Delivery | Failure the caller sees | Evidence |
|---|---|---|---|---|---|---|
| Booking API | guest - app | HTTP JSON | docs/openapi.yaml 2.0.0 | request/response; Idempotency-Key makes a POST safe to repeat | problem+json 400/402/403/404/409/422/429/503 | test_api.py |
| Read side | manager - reporting | HTTP JSON | GET /occupancy, docs/data-product-occupancy.md | request/response, behind by lastNote | stale, never wrong | docs/cqrs-read-model.md |
| Card company | app - card | SQL (stands in for HTTPS) | charge / refund with request ids, idempotent | at most once per request id | Unavailable after 1 s; breaker | docs/resilience-trace.md |
| Booking - outbox | app - db | one transaction | outbox row with the confirmation | exactly once with the booking | the booking fails too | docs/outbox-transaction-trace.md |
| Relay - broker | app - broker | Redis Streams XADD | BookingConfirmed 1.1 (docs/contracts) | at least once | waits and retries | docs/crash-windows.md |
| Broker - email | broker - notification service | XREADGROUP email | the same contract | at least once; dedupe by note id; 4 attempts then notes.dead | late email; dead letter | docs/delivery-trace.md |
| Broker - reporting | broker - reporting service | XREADGROUP reporting | the same contract | at least once; dedupe; replayable | stale projection | docs/partition-offset-trace.md |
| Primary - replica | db - replica | PostgreSQL streaming | physical replication | asynchronous, about 1 ms | stale read; fallback to primary | docs/replica-lag.md |
| Front desk - stays | desk - db | event append with expected version | stay_events | exactly once per version | ConcurrencyConflict | docs/event-store-trace.md |

## 5. Decisions traced to requirements and contexts

| Requirement (docs/quality-scenarios.md) | Context | Decision | ADR | Evidence |
|---|---|---|---|---|
| S1 performance: a search answers fast | Booking | cache-aside with versioned keys; reads on the replica | ADR-002, ADR-006 | cache-experiment.md, replica-lag.md |
| S2 integrity: a room is never sold twice | Booking | exclusion constraint; saga with Pending holding the room | ADR-003, ADR-008 | interleaving.md, saga-trace.md |
| S3 availability: bookings keep working when a part fails | Booking, Notifications | queue then outbox; guards around the card company | ADR-004, ADR-008, ADR-013 | outbox-trace.md, resilience-trace.md |
| S4 security: a guest sees only her own reservations | Booking | manage token for changes (T1 closed); reads still open (T2) - S4 is half met | ADR-015 | threat-model.md |
| S5 modifiability: new channels without touching bookings | Notifications | the note as a contract; separate service | ADR-009, ADR-010 | extraction-trace.md |
| S6 sustainability: no more running than needed | all | Redis Streams instead of Kafka; one app for Booking | ADR-012, ADR-009 | scorecard.md |
| S7 release independence | Notifications | gate and migration plan | ADR-010 | extraction-trace.md |
| Safe retry | Booking | Idempotency-Key, request ids at the card company | ADR-005 | retry-trace.md |
| History of a stay | Stays | event store | ADR-014 | event-store-trace.md |

Polyglot persistence (ADR-014): relational with constraints for Booking, an event store for Stays, projections for Reporting, a log for everybody's events.

## 6. Known limitations

- No BookingCancelled event: the projection keeps cancelled nights.
- The email can go out twice in window W5; a lost broker disk loses unread notes (docs/crash-windows.md).
- The rate limit and the breaker are per process.
- GET /reservations/{id} still answers anybody who guesses the id (T2 in docs/threat-model.md).
