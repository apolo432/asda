# Write side, read side

> P19 on the course site is a short brief: "use write-model events and a paused read-model consumer; apply events idempotently and compare an accepted write with a stale read; add an optional event field and explain compatible consumers and a rebuild; produce a read/write diagram, a versioned contract and a consistency rationale". Here on the hotel project, executed (Linux, Python 3.13, PostgreSQL 16, Redis 7).

## The diagram

```mermaid
flowchart LR
    G[Guest] -->|POST /reservations| W[Booking app :5080<br/>write side]
    W -->|one transaction:<br/>reservation + outbox note| H[(hotel database)]
    H -->|relay: publish, then mark| B[[broker: stream notes]]
    B -->|group email| N[notification service]
    B -->|group reporting| R[reporting service<br/>projection]
    R -->|nights + handled_notes,<br/>one transaction per note| D[(reporting database)]
    M[Manager] -->|GET /occupancy :5081<br/>read side| D
    G -->|GET /reservations/R101<br/>her own booking| W
```

| | Write side | Read side |
|---|---|---|
| Program | booking app, port 5080 | reporting service, port 5081 |
| Answers | "is this booking accepted?" - 201 or a refusal | "which rooms are taken on which nights, by type?" |
| Data | reservations, saga_runs, outbox (hotel database) | nights, handled_notes (reporting database) |
| Truth | the source: the exclusion constraint decides | a copy, built from the notes; can be thrown away and rebuilt |
| Consistency | strong: one transaction | eventual: behind by the relay and the consumer |

## What was seen

| Moment | Write side | Read side |
|---|---|---|
| Maya books R102 | 201 at once | shown 319 ms later (relay and consumer each poll every 200 ms) |
| Projection paused, Nora books R103 | 201, GET /reservations/R103 Confirmed | no R103; lastNote 9002 - still so 3 s later |
| Projection resumed | - | R103 shown 787 ms after the start (most of it the program starting) |
| Rebuilt from the log | - | the same five nights; the 1.0 note still has no room type |

At the moment Nora's booking was accepted, the newest note in the log was still 9002: the relay had not published 9003 yet. A read can be behind for two reasons - the relay and the consumer - and lastNote shows only the second.

## Consistency rationale

- Booking must be strongly consistent: two guests, one room, one answer. It stays on the write side, inside one PostgreSQL transaction and its exclusion constraint. No decision is ever taken from the read side.
- Occupancy reporting can be behind: a manager planning cleaning or prices loses nothing if a booking appears a second later. Every answer carries lastNote, so a reader can tell how far it has got.
- A guest reads her own booking from the write side (GET /reservations/R101, with read-your-writes from P12), never from the projection.
- The projection applies each note once (handled_notes in the same transaction), so a redelivery or a replay changes nothing (P16), and a rebuild gives the same answer.

## Limitations

- No BookingCancelled note exists yet: a cancelled booking keeps its nights in the projection.
- A rebuild can only use what the notes carried: the 1.0 note for R101 has no room type and never will. An upcaster that looks the type up while replaying (P20) would fill it.

```text
## 1 · The old producer (P18, contract 1.0)

  write side: POST /reservations (Omar, R8): 201 R101
  in the log: note 9001, payload {"room": "R8", "checkIn": "2026-12-24", "checkOut": "2026-12-25", "guestEmail": "omar@example.com", "reservationId": "R101"}

## 2 · The new app (P19, contract 1.1), and the read side

  read side (after the old note): lastNote 9001; nights: 2026-12-24 R8 None R101
  write side: POST /reservations (Maya, R7): 201 R102
  the read side showed R102 319 ms after the write was accepted
  in the log: note 9002, payload {"room": "R7", "checkIn": "2026-11-12", "checkOut": "2026-11-14", "roomType": "Standard", "guestEmail": "maya@example.com", "reservationId": "R102"}

## 3 · The projection paused (HOTEL_REPORT_PAUSED=1)

  write side: POST /reservations (Nora, R8): 201 R103
  write side: GET /reservations/R103: Confirmed
  read side (paused): lastNote 9002; nights: 2026-11-12 R7 Standard R102, 2026-11-13 R7 Standard R102, 2026-12-24 R8 None R101
  R103 on the read side: False; the newest note in the log is 9002
  read side (still paused, 3 s later): lastNote 9002; nights: 2026-11-12 R7 Standard R102, 2026-11-13 R7 Standard R102, 2026-12-24 R8 None R101

## 4 · The projection resumed

  R103 shown 787 ms after the reporting service was started again
  read side (caught up): lastNote 9003; nights: 2026-11-12 R7 Standard R102, 2026-11-13 R7 Standard R102, 2026-11-20 R8 Deluxe R103, 2026-11-21 R8 Deluxe R103, 2026-12-24 R8 None R101

## 5 · Rebuild from the log

  read side (rebuilt): lastNote 9003; nights: 2026-11-12 R7 Standard R102, 2026-11-13 R7 Standard R102, 2026-11-20 R8 Deluxe R103, 2026-11-21 R8 Deluxe R103, 2026-12-24 R8 None R101
  nights without a room type: 1 (the 1.0 note never carried one; a rebuild cannot invent it)
```
