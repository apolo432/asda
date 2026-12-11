# P03 design notes

## Why design before code
Low-level design decides which classes exist (Guest, Room, Reservation, ...), what data each class keeps, which methods it has, and which class calls which. We draw these decisions as UML diagrams before coding, because a change in a diagram is cheap and a change in code is expensive, and the pair agrees on one picture before anyone types.

## Where the methods live
- Cancel() lives in Reservation: cancelling changes the reservation's own status, and only the reservation knows its status. BookingService.Cancel only finds the reservation and calls it.
- HasOverlap() lives in ReservationStore: only the store can see all the reservations, so only it can check a request against them.

## Activity traces
- Omar, R7, 13–15 November, while Maya has 12–14: first diamond "Check-out after check-in?" Yes. Second diamond "A Confirmed booking shares a night?" Yes (the night of the 13th). The request ends at "Unavailable · save nothing".
- Nora, R7, 14–16 November: first diamond Yes. Second diamond No (Maya's stay 12–14 and Nora's 14–16 share no night, because the check-out day is not counted). The request continues: save the reservation as Confirmed, send the confirmation email, answer "Accepted R102".
- Omar, R8, 15–15 November: first diamond "Check-out after check-in?" No (15 is not after 15). The request ends at "InvalidDates · save nothing"; the second diamond is never reached.

## Prediction
Nora, R7, 14–16 November: Accepted R102. Her stay shares no night with Maya's 12–14, and Omar's refused request saved nothing, so the next id after R101 is R102.

## The race
Prediction: R7 will have 1 Confirmed reservation, because the second request will find the first one and answer Unavailable.

Result of `python hotel_booking.py --race`: R7 has 2 Confirmed reservations (Maya: Accepted R101, Omar: Accepted R102), so the prediction was wrong.

Both requests ran HasOverlap before either one called Save, so both saw an empty store and both were accepted. The problem is in Reserve, between store.has_overlap (the check) and store.save (the act): the slow step of half a second lets another request change the answer.

# P04 design notes

## Refactoring
A refactoring changes the structure of the code (where things live and what they depend on) and must not change what the app does.

Must stay the same:
- The tests: the 6 behaviour tests pass before and after, and no test body changes.
- The demo: it prints the same nine lines as in P03.
- The race: it still double-books R7 (2 Confirmed reservations), because the slow step stays inside Reserve for now.

## What our code breaks
- BookingService asks for exactly ReservationStore (D: dependency inversion). In P07 we would have to edit BookingService just to use a database.
- BookingService asks for exactly EmailSender (D and O). Adding SMS confirmations would mean editing BookingService, and a test cannot make the email fail on purpose, so it cannot prove that a failed email keeps the booking.

## Proof
- Tests: 8 passed, 0 failed (`python -m unittest -v`): the 6 from Step 2, plus R6 and SMS.
- Demo: same. `python main.py` prints the same nine lines as in P03.
- Race: same. `python main.py --race` still shows "Double booking!" with 2 Confirmed reservations for R7.

# P06 design notes

## Before
- Tests: 8 passed (`python -m unittest -v`).
- Demo: `python main.py` prints the same nine lines as in P03.
- Race: `python main.py --race` shows "Double booking!" with 2 Confirmed reservations for R7.

## Modules

| Module | Public contract (others may use) | Internal code (only the module, the wiring and the tests) |
|---|---|---|
| Rooms | Room, the room catalog promise (RoomCatalog) | InMemoryRoomCatalog |
| Reservations | BookingService, BookingResult, Reservation, DateRange, Guest, ReservationStatus, the store promise (ReservationStore) | InMemoryReservationStore |
| Payments | PaymentStatus, the payment service promise (PaymentService) | SimulatedPaymentService |
| Notifications | Confirmation, the notification sender promise (NotificationSender) | EmailNotificationSender, SmsNotificationSender |

`main.py` (the wiring) is the only app file that names internal classes. The tests may name them too.

## Architecture rules
1. Reservations uses only the public contracts of other modules: BookingService may use the Notifications contract, never the email sender.
2. Rooms does not depend on any other module: it knows nothing about reservations, money or messages.
3. Payments and Notifications do not depend on Reservations: the arrows point one way, from Reservations outwards, so there is no dependency circle.

The rules are import-linter contracts in `pyproject.toml`; `lint-imports` checks them.

## Broken on purpose
Prediction: rule 1 fails and names `reservations.booking` and `notifications.internal`.
Result: with `from hotel_booking.notifications.internal import EmailNotificationSender` added to `hotel_booking/reservations/booking.py`, rule 1 "Reservations uses only the public contracts of other modules" was broken, and the message named `hotel_booking.reservations.booking -> hotel_booking.notifications.internal (l.9)`. The 8 tests stayed green. After removing the line: 3 kept, 0 broken.

## After
- Tests: 8 passed, and `lint-imports`: Contracts: 3 kept, 0 broken.
- Demo: the same nine lines.
- Race: still "Double booking!" with 2 Confirmed reservations for R7.

Same as Before: moving the code into modules did not change what the app does.

# P07 design notes

## API decisions
- Free rooms come in text order of the room number, so R10 comes before R7, and `after` compares text the same way.
- A client compares the error's `title` (Unavailable, InvalidDates, UnknownRoom, InvalidRequest, NotFound); `detail` is a sentence for people and may change.
- The room type is not a fixed list in the contract: it is catalog data from the rooms table (Standard, Deluxe), so a new type needs no API change.

## API tests
- GET /rooms/availability for 12–14 Nov → 200 with R7 and R8.
- POST /reservations for Maya, R7, 12–14 Nov → 201 R101; then Omar, R7, 13–15 Nov → 409 Unavailable.
- POST /reservations for R8, 15–15 Nov → 400 InvalidDates as application/problem+json.
- DELETE /reservations/R101 → 204; the same request again → 404 NotFound.

Changing the expected 409 to 201 in the second test made it fail with `201 != 409`; changed back, all green.

## After
- Checks: 15 green: 12 tests (8 behaviour + 4 API) and `lint-imports`: Contracts: 3 kept, 0 broken.
- The seven requests in docs/api-check.md answered exactly as expected.
- Restart check: Maya's R102 survived the app restart; the reservations table shows R101 Cancelled and R102 Confirmed.

# P08 design notes

## Cache rule
Booking and cancelling never read the cache: BookingService always asks PostgreSQL, so a stale copy can mislead a search but never decides a booking.

## Experiment switches
`python main.py --no-cache` (the cache keeps no copies) and `python main.py --no-invalidation` (bookings do not raise the version) rebuild the "No cache" and "Stale result" situations with the finished code. They change only the wiring in main.py; `python tools/run_experiment.py` uses them to run the whole experiment.

## After
- Checks: 17 green: 14 tests (8 behaviour + 6 API) and `lint-imports`: Contracts: 3 kept, 0 broken.
- Removing the invalidation from POST made `test_a_booking_and_a_cancel_make_the_next_search_fresh` fail (the search still listed R7); put back, all green.
- docs/cache-experiment.md: 2,000 → 2 database queries for 1,000 searches, the stale result, the fresh answer after invalidation, and the hot key.

# P09 design notes

## The bug
Every test sent one request at a time, so none could find it: two bookings for R7 at the same moment both passed the overlap check and both were saved (`tools/race_http.py`, docs/interleaving.md).

## What changed in the code
- Reservation ids come from the PostgreSQL sequence `reservation_ids` (`next_reservation_id`), not from counting rows: counting gave two requests the same R101.
- The store contract promises that `save` refuses an overlapping reservation with `OverlapRejected`. The list store keeps it with a check under its lock; PostgreSQL keeps it with the exclusion constraint `reservations_no_overlap`.
- `BookingService.reserve` keeps the pre-check and turns `OverlapRejected` into `Unavailable`, so the guest gets 409 either way.
- `main.py` reads `HOTEL_SLOW_STEP` (seconds between check and save) and `HOTEL_PORT` (a second instance on 5081).

## After
- Checks: 19 green: 16 tests (8 behaviour + 8 API) and `lint-imports`: Contracts: 3 kept, 0 broken.
- Removing the check from the list store's `save` made both new tests fail (`[201, 201]` and `OverlapRejected not raised`); put back, all green.
- The race against two instances: one 201, one 409, one confirmed reservation. A direct INSERT in psql is refused.
- docs/interleaving.md: the trace and the four repairs with their costs; docs/adr-003-booking-concurrency.md: the decision.

# P10 design notes

## Choosing a concurrency model
- Actor: rejected, it would serialise each room's bookings and move the booking rule out of the database.
- Reactive pipeline: rejected, there is only one stage.
- Fork–join: rejected, nobody waits for the email and it is not part of the booking.
- Structured concurrency: rejected, the email must outlive the request that caused it.
- Software transactional memory: rejected, there is no shared state to compose.
- Kept: a bounded queue with one worker, because the work is one stage that nobody waits for and it needs a limit.
- It still cannot survive the process dying: a killed app loses the queued emails (P17: transactional outbox).

## Experiment switches
`python main.py --no-queue` sends the email inside the request (Step 1) and `--no-drain` stops without draining. They change only the wiring in main.py; `python tools/queue_experiment.py` uses them.

## After
- Checks: 22 green: 19 tests (8 behaviour + 11 API) and `lint-imports`: Contracts: 3 kept, 0 broken.
- With a 1-second email sender a booking answers in milliseconds; the burst of 30 into a queue of 10 accepted every booking and refused some confirmations, counted on GET /stats.
- Ctrl+C drains the queue: completed equals accepted and queued is 0.

# P11 design notes

## The problem
A client that gets no reply cannot tell a lost request from a lost reply. Without a key, Maya's retry after a lost reply got 409 for her own room (docs/retry-trace.md, Step 1).

## What changed in the code
- `db/init.sql`: the table `idempotency_keys` (key is the primary key, request_hash, reservation_id, created_at).
- `reservations/idempotency.py`: the contract `IdempotencyStore` (claim, complete, release) and `KeyClaim`. It lives in Reservations because the key and the booking must be written in one transaction.
- `reservations/internal.py`: `InMemoryIdempotencyStore` for the tests, `PostgresIdempotencyStore` for the app; the PostgreSQL store now flushes instead of committing, and retries an INSERT once after a deadlock.
- `api.py`: POST /reservations reads `Idempotency-Key`; claims the key, books, completes the key; a repeat with the same hash answers the stored 201, a different hash answers 422. Every endpoint hands its answer to the unit of work.
- `main.py`: one transaction per request for the reservations and the keys; it commits only a 2xx answer.
- `api_retry.py`: `with_backoff` with exponential backoff from 100 ms to 3200 ms, full jitter and a deadline measured on a clock.

## After
- Checks: 26 green: 23 tests (8 behaviour + 15 API) and `lint-imports`: Contracts: 3 kept, 0 broken.
- `--demo` and `--race` print the same as before: the booking rule from P09 is untouched.
- A request without the header behaves exactly as in P10.

# P12 design notes

## The problem
Every read and every write went to one PostgreSQL. A second PostgreSQL that copies the first (a replica) can take the reads, but it copies a moment later: about 1 ms when quiet, about 100 ms after a burst (docs/replica-lag.md). A guest who books and refreshes inside that moment is told her booking does not exist.

## What changed in the code
- `docker-compose.yml`: the service `replica` (pg_basebackup from `db` on its first start, then streaming), port 5433; `db` reads `db/pg_hba.conf`, which lets the replica connect for replication.
- `db/init.sql`: the replication slot `replica`, so the primary keeps the changes a stopped replica has not received.
- `hotel_booking/api_reads.py`: `ReadFrom` (primary or replica), `ReadAnswer`, and `ReadYourWrites`, which sets the cookie `hotel-wrote-at` after a write and sends that client's reads to the primary for 5 seconds.
- `hotel_booking/api.py`: the new endpoint `GET /reservations/{id}`; the search and this endpoint read through `reads`, and every read answers with the header `Hotel-Read-From`; a 201 or a 204 sets the cookie.
- `hotel_booking/reservations/booking.py`: `find_reservation`.
- `main.py`: a second engine for the replica; `reads` falls back to the primary when the replica does not answer (`OperationalError`).

## After
- Checks: 27 tests (8 behaviour + 19 API) and `lint-imports`: Contracts: 3 kept, 0 broken.
- With replay paused, a read with the cookie answers 200 from the primary; without it, 404 from the replica; after 5 seconds the cookie no longer counts.
- A stopped replica does not stop the app: reads go to the primary, bookings carry on.
- The primary does not wait for the replica (`sync_state = async`).

# P12b design notes

## The problem
A booking now takes a deposit of 120 EUR a night, and the money lives in a second PostgreSQL (the payments database) that commits on its own. Committing the two one after the other leaves a moment when half the job is done: a crash there left booking R901 with no payment (docs/two-databases.md, Step 2).

## What changed in the code
- `docker-compose.yml`: the service `payments` on port 5434; `max_prepared_transactions=10` on db, the replica and payments.
- `db/payments.sql`: the tables `accounts` and `payments` and the guests' starting balances. `db/init.sql`: the table `decisions`, the coordinator's log.
- `hotel_booking/payments`: `PaymentService.take_deposit` with the result Paid, Declined or Unavailable; `InMemoryPaymentService` for the tests and the demo, `PostgresPaymentService` for the app.
- `hotel_booking/reservations/booking.py`: the deposit (120 EUR a night) is taken before the save; a declined or unreachable payment stops the booking.
- `hotel_booking/api_commit.py`: `TwoPhaseCommit` (PREPARE on both, the decision row, COMMIT PREPARED on both; any "no" rolls back everything that was asked) and the PostgreSQL participant and decision log.
- `hotel_booking/api.py`: 402 DepositDeclined and 503 NotBooked.
- `main.py`: a second session per request for the payments database; a request that took a deposit is committed by the coordinator, any other request by the hotel database alone; `HOTEL_CRASH_BETWEEN_PHASES=1` stops the app between the phases.

## After
- Checks: 31 tests and `lint-imports`: Contracts: 3 kept, 0 broken. `--demo` and `--race` print the same as before.
- Two-phase commit about doubles the commit time of a booking (docs/two-phase-cost.md).
- A coordinator that dies between the phases leaves locked rows until a person finishes them from the decisions table (docs/two-databases.md, Step 5).

# P12c design notes

## The problem
- P12b's confirmation email lived in a queue in memory: killing the app after a booking lost it for good (docs/outbox-trace.md, Step 1).
- The money moves to a card company, which will never hold a transaction open for the hotel, so two-phase commit cannot include it.
- The front desk's tablet works offline, and the app could not tell an out-of-date edit from an edit made at the same moment elsewhere.

## What changed in the code
- `docker-compose.yml`: the service `broker` (a second Redis with appendfsync always) on port 6380.
- `db/init.sql`: `rooms.in_service`; `reservations.status` may be Pending, and Pending holds the room in `reservations_no_overlap`; `special_request` and `version`; the tables `outbox`, `emails`, `saga_runs` and `clashes`. `db/payments.sql`: the card company's `accounts` (with `closed`) and `charges`, one row per request id.
- `hotel_booking/notifications/outbox.py`, `broker.py`, `email_service.py`: the confirmation is an outbox row in the confirm step's transaction; the relay publishes, then marks sent; the email service records each note id and skips a repeat.
- `hotel_booking/api_saga.py`: the booking as a saga - hold (Pending), charge (request id c-R...), confirm; a refused later step is compensated (the room let go, refund r-R...); every unfinished run is carried on at start; a refund that cannot be made leaves the run stuck in the in-tray.
- `hotel_booking/reservations/versions.py`: the version vector (machine A is the app, machine B the tablet) and PUT /reservations/{id}/special-request: Applied, VersionStale or EditClash.
- `hotel_booking/api_commit.py`, `test_commit.py` and `tools/commit_cost.py` are gone with two-phase commit.

## After
- Checks: 45 tests and `lint-imports`: Contracts: 3 kept, 0 broken. `--demo` and `--race` print the same as before.
- A crash can repeat a note, never lose it; the email service sends each email once.
- A crash between the charge and the confirmation is finished at the next start; a closed card is the one case left to a person (the in-tray query in docs/saga-trace.md).

# P13 design notes

- No code changed: P13 is the decision, with the app as evidence (docs/service-boundaries.md, docs/scorecard.md, ADR-009, S7, the draw.io page "Service boundaries").
- The first thing the two teams must agree on before the notification service can be released alone: the note's fields and their meaning (reservation id, guest email, room, check-in, check-out) as a written contract with a test, so neither team can change it without the other knowing.

# P14 design notes

Interpretation of the P14 brief (service contract, failure sequence, migration plan) on the hotel project.

## What changed
- `docs/contracts/booking-confirmed.v1.json`, `docs/notification-contract.md` and `test_contract.py`: the note as a contract, tested on both sides (4 tests).
- `notification_service.py` and `notify-db` (`db/notifications.sql`): the notification service as its own program with its own database.
- `main.py`: the gate `HOTEL_EMAILS_IN_APP` (1 by default, the way back).
- `tools/move_emails.py`: the one migration step that moves data; `tools/extraction_experiment.py`: the rehearsal.
- `docs/migration-plan.md`, `docs/extraction-trace.md`, ADR-010.

## After
- Checks: 49 tests and `lint-imports`: Contracts: 3 kept, 0 broken.
- 5 notes, 5 emails through cutover, service down, service release and rollback.

# P15 design notes

Interpretation of the P15 brief (reliable queue lab) on the hotel project's own broker, executed.

## What changed
- `hotel_booking/notifications/broker.py`: pending notes are claimed again only after their wait (500, 1000, 2000 ms), with the attempt number; `dead_letter` writes notes.dead and acknowledges.
- `hotel_booking/notifications/email_service.py`: `deliver_one` decides done, retry or dead; infrastructure errors count no attempt.
- `main.py`: the switches HOTEL_CRASH_BEFORE_ACK and HOTEL_EMAIL_REFUSE.
- `tools/replay_dead.py`, `tools/poison_experiment.py`, `test_queue.py` (6 tests).
- `docs/delivery-trace.md`, `docs/queue-failure-matrix.md`, `docs/dead-letter-runbook.md`, ADR-011.

## After
- Checks: 55 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P16 design notes

Interpretation of the P16 brief (log, partitions, consumer groups, replay); Kafka simulated, not run.

## What changed
- `hotel_booking/notifications/broker.py`: the broker takes a group and a consumer name; dead letters say which group.
- `hotel_booking/reporting/projection.py`, `reporting_service.py`, `db/reporting.sql`, `report-db` (port 5436): the reporting service, a second consumer group with its own database and an idempotent nights projection.
- `tools/log_lab.py`: a two-partition log with keys, offsets and two groups. `tools/groups_experiment.py`: the two groups on the app's stream, a stop, a replay and a rebuild.
- `test_reporting.py` (3 tests), `docs/partition-offset-trace.md`, ADR-012.

## After
- Checks: 58 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P17 design notes

Interpretation of the P17 brief (saga, outbox, crash windows, bounded exactly-once claim) on the saga and outbox built in P12c.

## What changed
- `hotel_booking/notifications/email_service.py` and `main.py`: the switch HOTEL_CRASH_AFTER_SEND (window W5).
- `tools/crash_window_experiment.py`: one booking per window, each finished by a normal restart, effects counted at the end.
- `docs/saga-states.md` (state diagram and what each state means), `docs/outbox-transaction-trace.md` (the three transactions, statement by statement), `docs/crash-windows.md` (W1-W7 and the exactly-once claim with its boundary).

## After
- Checks: 58 tests and `lint-imports`: Contracts: 3 kept, 0 broken.
- Every database effect once per booking; the email twice in W5 only, as the claim says.

# P18 design notes

Interpretation of the P18 brief (a slow dependency, five guards) on the card company.

## What changed
- `hotel_booking/api_resilience.py`: CircuitBreaker, Bulkhead, RetryBudget, TokenBucket and ResilientCardCompany.
- `hotel_booking/api.py`: the rate limit on POST /reservations (429 TooManyRequests, Retry-After: 1) and cardCompanyGuards on GET /stats; contract 1.7.0.
- `main.py`: the guards around the card company (HOTEL_RESILIENCE), the slow card company switch (HOTEL_CARD_SECONDS), a bigger pool to the card company's database.
- `test_resilience.py` (7 tests), `tools/resilience_experiment.py`, `docs/resilience-trace.md`, `docs/resilience-failure-matrix.md`, ADR-013.

## After
- Checks: 65 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P19 design notes

Interpretation of the P19 brief (projection lag, a compatible message change) on the reporting service from P16.

## What changed
- Contract 1.1: the optional `roomType` (Confirmation.room_type, the outbox payload, Note.confirmation, the JSON Schema and its 1.0 example).
- `hotel_booking/reporting/projection.py`, `db/reporting.sql`: nights.room_type, NULL for a 1.0 note.
- `reporting_service.py`: the read side, GET /occupancy on port 5081 with lastNote; HOTEL_REPORT_PAUSED.
- `test_contract.py` (3 version tests), `test_reporting.py` (1 more), `tools/projection_experiment.py`, `docs/cqrs-read-model.md`, the versions table in `docs/notification-contract.md`.

## After
- Checks: 69 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P20 design notes

Interpretation of the P20 brief (event store, snapshot, expected version, upcaster, storage choice, data product).

## What changed
- `hotel_booking/stays/`: the front desk's context - `event_store.py` (append with expected version, snapshots, read-time upcaster; in memory and on PostgreSQL) and `stay.py` (the fold and two commands).
- `db/stays.sql` (stay_events, stay_snapshots), mounted after init.sql in docker-compose.yml.
- `docs/events/stays-supplied.jsonl` (the supplied stream), `test_stays.py` (8 tests), `tools/event_store_lab.py`.
- `docs/event-store-trace.md`, ADR-014 (storage per context), `docs/data-product-occupancy.md` (contract, retention, privacy).

## After
- Checks: 77 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P21 design notes

Interpretation of the P21 brief (integrated specification, threat model, a demonstrated mitigation).

## What changed
- `hotel_booking/api_tokens.py`: the manage token (issue, verify, several keys).
- `hotel_booking/api.py`: manageToken on 201; Reservation-Token required on DELETE and PUT special-request (403 NotYourReservation); contract 2.0.0.
- `test_tokens.py` (7 tests); `test_api.py` and `tools/saga_experiment.py` send the token.
- `tools/threat_demo.py`, `docs/architecture-spec.md` (C4, connector contracts, traceability), `docs/threat-model.md` (STRIDE, T1 demonstrated), ADR-015.

## After
- Checks: 84 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P22 design notes

Interpretation of the P22 brief (a compatible release of a breaking contract change).

## What changed
- `hotel_booking/api.py`, `api_tokens.py`: HOTEL_TOKEN_MODE optional/required; AuditRecord for every change or refused attempt.
- `db/init.sql` and `db/migrations/2026-12-10-audit-log.sql`: audit_log.
- `main.py`: the mode and the audit writer.
- `docs/contracts/history/` (1.7.0, 1.8.0, 2.0.0), `tools/contract_diff.py`, `docs/requests/release/`, `test_release.py` (8 tests), `tools/rollout_experiment.py`.
- `docs/migration-runbook.md`, `docs/contract-test-evidence.md`. requirements.txt: pyyaml.

## After
- Checks: 92 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P23 design notes

- `hotel_booking/api.py`: a structured log line per request (ts, trace, method, path, status, ms) with X-Request-Id kept or made and sent back; pendingNotifications on GET /stats.
- `main.py`: the pending-notification query. `test_telemetry.py` (3 tests), `tools/telemetry_experiment.py`, `docs/telemetry-experiment.md`.
- Checks: 95 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P24 design notes

- `tools/carbon.py`, `test_carbon.py` (3 tests), `docs/carbon-report.md`. No change to the app.
- Checks: 98 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P25 design notes

- `tools/fitness.py` (F1-F4), `docs/fitness-functions.md` (catalog, evidence, ownership map, an ambiguous responsibility). No change to the app.
- Checks: 98 tests and `lint-imports`: Contracts: 3 kept, 0 broken.

# P26 design notes

- `docs/technology-assessment-ai-replies.md`: decision question, three sources with their limits, inferences kept apart from claims, questions for specialists, a reviewed synthetic-data pilot, an exit plan and a no-adoption option. No change to the app.

# P27 design notes

- `docs/portfolio.md` (the map, evidence kinds, one rule traced), `docs/review-sheet.md` (self-review rehearsal and a sheet for the classmate), S4 corrected in `docs/quality-scenarios.md` after the review found it read as met. No change to the app.

# P28 design notes

- `tools/defense_demo.py`: the three required scenarios on empty databases, with HOTEL_SLOW_STEP=0.5 so the race and the lost reply are certain; prints start, action, visible result and saved rows. No change to the app.
- `docs/defense-scenarios.md` (cards and recorded output, plus the same with curl), `docs/defense-note.md` (for the student to complete), roadmap items 4-6.
- The whole stack in containers (after P28): `Dockerfile` (one image for main.py, notification_service.py, reporting_service.py) and the services app, reporting (profile app) and notifications (profile notify) in docker-compose.yml. The code reads the servers' host names from HOTEL_*_HOST (localhost by default, so tests and tools are unchanged) and listens on HOTEL_LISTEN. GET /stats pendingNotifications with HOTEL_EMAILS_IN_APP=0 counts notes not yet handed to the broker, because the emails are then recorded in notify-db.
- `stack-check.sh`: the stack in containers checked end to end - tests and import contracts inside the image, then with curl the three defense scenarios, 402/403/204/422, the read side, the rate limit and the extracted notification service; prints PASS/FAIL and leaves the stack running.
