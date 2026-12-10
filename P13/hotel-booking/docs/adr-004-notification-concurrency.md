# ADR-004: Send confirmation emails from a bounded queue

- Status: Accepted, 9 December 2026
- Extends ADR-003 (the booking rule in the database).

## Context
Sending the confirmation email inside the booking request made every booking wait
for the mail server: with a 1-second sender, 30 bookings took 30.3 s
(docs/queue-trace.md). The room is the guest's the moment the reservation commits;
the email only repeats what the 201 response already said.
The first fix, an unbounded queue, answers at once but keeps every job in memory:
a burst of 30 left 29 jobs waiting, and a burst of 30,000 would keep
30,000 until the process died, taking the bookings with it.

## Decision
Send confirmations from a bounded in-memory queue drained by a background worker
(`QueuedNotificationSender`).
- Capacity 10 (`HOTEL_QUEUE_CAPACITY`), 1 worker (`HOTEL_WORKERS`).
- When the queue is full a confirmation is refused and counted, never waited for.
  The booking still succeeds: a confirmation is not a booking.
- GET /stats publishes four counters: notificationsAccepted, notificationsRejected,
  notificationsCompleted and notificationsQueued, with
  accepted = completed + queued once nothing is in flight.
- Stopping the app drains the queue before the worker stops.

## Alternatives considered
- **No queue, send inside the request:** every guest waits for the mail server, and
  a mail-server outage looks like a failed booking.
- **An unbounded queue:** the limit becomes the machine's memory, chosen by accident.
- **An actor per room:** serialises each room's bookings and moves the booking rule
  out of the database, which ADR-003 decided against; far more than one email needs.
- **A reactive pipeline:** built for many stages with backpressure in the protocol;
  this work has one stage.
- **Fork–join:** splits work the caller waits for; nobody waits for the email, and it
  is not part of the booking.
- **Structured concurrency:** keeps a task inside the request's scope; the point here
  is that the email outlives the request.
- **Software transactional memory:** composes shared in-memory state; there is no
  shared state here except the queue, which is already thread-safe.

## Consequences
- A booking answers in milliseconds and no longer depends on the mail server.
- Under a burst some guests get a room and no email: 19 of 30 in the
  measured burst. That is now a counted number, not a silent delay.
- The counters are the monitoring: rejected above zero in normal running means the
  bound, the worker count or the sender is wrong.
- The queue is in memory. Ctrl+C drains it; a killed process loses it, and nothing
  records what was lost.

## When to revisit
- When a lost confirmation stops being acceptable: the transactional outbox (P17).
- When notificationsRejected is regularly above zero.
- When a second kind of background job appears: then a real job runner becomes
  cheaper than hand-rolled workers.
