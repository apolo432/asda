# ADR-014: each bounded context keeps its data the way its questions need

## Status

Accepted, 10 December 2026 (P20). Interpretation of the P20 brief on the hotel project.

## Context

The hotel now has five places where data lives, and they answer different questions:

| Context | Its main question | Needs |
|---|---|---|
| Booking (Rooms, Reservations, saga) | "can this room be sold for these nights?" | one answer under concurrency: a constraint, a transaction |
| Stays (front desk, P20) | "what happened to this guest, in what order, and who did it?" | every change kept, in order, with who; two desks must not both act on one stay |
| Reporting (P16, P19) | "how many nights of each type are booked?" | fast reads; can be behind; can be thrown away and rebuilt |
| Notifications (P14) | "was this note emailed?" | one row per note id |
| The log (broker) | "what happened, for every reader" | ordered, replayable |

## Decision

| Context | Storage | Why |
|---|---|---|
| Booking | relational, current state (PostgreSQL tables + exclusion constraint) | the database enforces "one booking per room and night" at once; history is not its job |
| Stays | event store (stay_events, append-only, expected version; snapshots) | the history is the point - an audit of every check-in and room move - and the expected version stops two desks |
| Reporting | projection tables, rebuilt from the log | its data is a copy; a rebuild proved it gives the same answer (P16, P19) |
| Notifications | a table of handled note ids | deduplication only |
| Log | Redis Streams (ADR-012) | ordered and replayable, for several readers |

## Consequences

- The booking rule stays in one database with one constraint; event-sourcing it would move the rule into application code and a version check per room.
- Stays keep their full history at the price of reading through events (snapshots bound this) and of upcasters whenever an event's shape changes.
- Five stores to run and back up. Only Booking and Stays are sources of truth; Reporting and Notifications can be rebuilt from the log as long as the log keeps the notes (a retention rule: docs/data-product-occupancy.md).

## Rejected

- Event-sourcing the bookings too: the double-booking guarantee would be a version check on a room's stream instead of an exclusion constraint, and every overlap query would need a projection first.
- Keeping stays as an updated row with a status: the room moves and who did what would be lost, and two desks would overwrite each other without noticing.
- One database for everything: the reporting load and the booking load would compete, and the contexts would start reading each other's tables again (P13).
