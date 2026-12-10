# Contract: BookingConfirmed, version 1

> P14 on the course site is a short brief: "plan an incremental extraction with a clear contract and recovery path; produce a service contract, a failure sequence and a migration plan". The steps below are my interpretation of that brief on the hotel project, continuing ADR-009 from P13.

The one thing that crosses from the booking app to the notification service (ADR-009). The machine-readable form is `docs/contracts/booking-confirmed.v1.json`; `test_contract.py` checks both sides against it.

## Who

| Role | Team | Program |
|---|---|---|
| Owner and producer | booking team | the booking app: the outbox row, published by the relay |
| Consumer | marketing team | the notification service (`notification_service.py`) |

## The message

One entry of the Redis stream `notes` on the broker (port 6380), read by the consumer group `email`.

| Field | Type | Meaning |
|---|---|---|
| note | text of digits | The outbox id. One per note, and the same on every redelivery: the consumer deduplicates by it. |
| event | `BookingConfirmed` | What happened. Other events would get other names. |
| reservation | `R` + digits | The reservation the note is about. |
| payload | JSON text | `reservationId`, `guestEmail`, `room`, `checkIn`, `checkOut` (dates as 2026-11-12). Everything the email needs: the consumer may not ask the booking app for anything else. |

## What each side may rely on

- Delivery is at least once: a note can arrive twice (P12c Step 2). The consumer records the note id in its own `emails` table and sends nothing the second time.
- A note exists only for a confirmed booking: the outbox row commits with the confirmation.
- No order is promised between notes. The consumer must not assume note 9003 comes after 9002.
- Delay: the booking never waits for the consumer. While the consumer is down, notes wait in the broker (and, while the broker is down, in the outbox).

## How it may change

| Change | Compatible? | What to do |
|---|---|---|
| Add a field to the payload | yes | Release the producer; the consumer ignores fields it does not know (tested). |
| Rename or remove a field, change a type or meaning | no | Publish `BookingConfirmed.v2` beside v1; the consumer reads both; v1 stops only when the consumer team says so. |
| Change the stream or the group name | no | Treat as a migration (docs/migration-plan.md). |

Both teams run `python -m unittest test_contract` before every release of their program.
