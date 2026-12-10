# Individual defense note

Student: ______________________ · Group 23-312 SW · Date of defense: __________

## The system in two sentences

A hotel booking service (FastAPI, PostgreSQL, Redis) that never sells a room twice for the same night, takes a deposit from an outside card company and emails a confirmation. It started as one module in P03 and ends as a modular monolith with two services split out (notifications, reporting), an outbox, a saga and a manage token.

## The decision I defend

ADR-008: the room, the saga's state and the outbox note are written in one PostgreSQL transaction; only the card company and the email are outside it.

- Why: two-phase commit (P12b) held locks across the network and blocked bookings while the card company was slow (two-phase-cost.md); the saga with compensation does not.
- Evidence: defense scenarios 1-3 (docs/defense-scenarios.md), crash-windows.md W1-W7, resilience-trace.md.
- What it costs: a Pending state the guest can see; compensations (refunds) to write and test; one email can repeat in window W5.

## The limitation I state first

S4 is half met: another guest's reservation cannot be changed without the manage token, but can still be read by guessing its id (threat T2). Roadmap item 1 closes it.

## How the portfolio was made

The code and documents were written with the help of an AI assistant (Claude, Anthropic). My own part:

- ______________________________________________
- ______________________________________________

What I ran and checked myself before the defense: ______________________________________________

## Questions I expect

| Question | Short answer | Where to show it |
|---|---|---|
| What stops a double booking if both requests pass the check? | the exclusion constraint in PostgreSQL | scenario 1; db/init.sql, reservations_no_overlap |
| What if the guest's reply is lost? | the same Idempotency-Key returns the same reservation | scenario 2 |
| What if the email server or broker is down? | the booking is confirmed; the note waits in the outbox | scenario 3; GET /stats |
| Why not Kafka? | one consumer group per reader is enough today; Redis Streams already runs; Kafka mapped in ADR-012 | partition-offset-trace.md |
| Which measurement would you trust least? | the carbon numbers: calculation on assumed power and grid intensity | carbon-report.md |
