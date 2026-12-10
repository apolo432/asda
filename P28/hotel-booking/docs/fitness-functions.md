# Fitness functions and team boundaries (P25)

`python tools/fitness.py` runs F1-F4 and exits 1 when any fails. Run locally (Linux, Python 3.13, PostgreSQL 16).

## Catalog

| # | Characteristic | Input | Check | Expected | Owner | Frequency | Kind | When it fails |
|---|---|---|---|---|---|---|---|---|
| F1 | Integrity: a room is sold once per night | two bookings for the last free room at the same moment; a save that overlaps a stay | test_api P09 tests | one 201 and one 409; one row; the store refuses the overlap | booking team | every change (tests) | automated | stop the release; find the change that broke the rule; add the failing case as a test |
| F2 | Modifiability: modules use only public contracts; Notifications never writes a reservation | the code | lint-imports; search notifications/ for INSERT/UPDATE/DELETE on reservations | 3 kept, 0 broken; none | booking team (marketing reviews notifications/) | every change | automated | the change is redesigned through the public contract, never by widening the contract to let it pass |
| F3 | Availability: no guest left without a confirmation | the hotel database | the oldest outbox note with no row in emails | younger than 600 s (**proposed**) | marketing team | every 5 minutes in operation; on demand here | automated where the database runs | check broker, relay, email service and notes.dead (runbook of P15); replay after the cause is fixed |
| F4 | Compatibility: no client breaks without a new major version | docs/openapi.yaml and the last released contract | tools/contract_diff.py | 0 breaking changes | booking team | every change to the contract | automated | a breaking change needs a new major version and the runbook of P22 - not a quiet edit |
| F5 | Sustainability: energy per successful booking does not grow unnoticed | metered power and booking count | tools/carbon.py with measured inputs | not above last quarter's value | operations | quarterly | future work: no meter yet | review what was added since; P24's assumptions first |
| F6 | Ownership: Notification owns its delivery state | the containers and databases | manual review of docker-compose.yml and the notifications DB | emails only in notify-db, read by nobody else | marketing team | each release of the notification service | manual | move the table back to its owner |

## Evidence

F3 made to fail on purpose: a note 20 minutes old with no email was added to the local database, then removed.

```text
F1 PASS    Integrity: one room, one booking per night   owner: booking team    2 checks, 0 failed
F2 PASS    Modifiability: module boundaries             owner: booking team    Contracts: 3 kept, 0 broken; Notifications writing reservations: none
F3 FAIL    Availability: no confirmation left owed      owner: marketing team  1 pending, oldest 1201 s (limit 600 s, proposed)
F4 PASS    Compatibility: the published contract        owner: booking team    0 breaking, 0 compatible changes
exit 1
```

After removing it:

```text
F1 PASS    Integrity: one room, one booking per night   owner: booking team    2 checks, 0 failed
F2 PASS    Modifiability: module boundaries             owner: booking team    Contracts: 3 kept, 0 broken; Notifications writing reservations: none
F3 PASS    Availability: no confirmation left owed      owner: marketing team  0 pending, oldest 0 s (limit 600 s, proposed)
F4 PASS    Compatibility: the published contract        owner: booking team    0 breaking, 0 compatible changes
exit 0
```

With the database stopped, F3 answers NOT RUN - never PASS: a check that could not look must not say all is well.

## Ownership map

| Thing | Owner | Others may | Agreement between them |
|---|---|---|---|
| Rooms, reservations, saga_runs, idempotency keys, the exclusion constraint | booking team | read through the API only | docs/openapi.yaml (F4) |
| outbox and the relay | booking team | - | the note is written with the booking (P12c) |
| BookingConfirmed note | booking team (producer) | marketing and reporting consume | docs/contracts/booking-confirmed.v1.json, test_contract.py |
| notification service, notify-db, emails, notes.dead | marketing team | - | the runbook of P15 |
| reporting service, report-db, GET /occupancy | reporting team | anyone reads the data product | docs/data-product-occupancy.md |
| stay_events (front desk) | front-desk team (today: the booking team) | read | expected version on every append |
| HOTEL_TOKEN_KEYS, audit_log | operations | booking team reads the audit | docs/migration-runbook.md |

## An ambiguous responsibility, reviewed

The **emails table in the hotel database** (P12c-P13) was written by the email loop inside the booking app and read by nobody else - so which team owned it? After P14 the notification service keeps its own copy in notify-db, but the in-app loop (the way back, HOTEL_EMAILS_IN_APP=1) still writes the hotel database's copy. Decision: marketing owns both copies until step 7 of the migration plan removes the in-app loop and the hotel copy; until then F6 is checked by hand on each release.

## Homework

| Function | Failure response | Threshold needing stakeholder approval |
|---|---|---|
| F1 | stop the release, add the case as a test | - (a rule, not a threshold) |
| F2 | redesign through the contract | - |
| F3 | follow the P15 runbook | **600 s**: how long a guest may wait for a confirmation is a promise to guests - the hotel manager and marketing decide it, not developers; developers only say what it costs to meet |
| F4 | new major version and the P22 runbook | - |
