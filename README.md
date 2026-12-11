# ASDA practice portfolio

Advanced Software Design & Architecture, group 23-312 SW.

One folder per practice, named by its lesson code. Each folder holds the complete project at the end of that practice. Each practice continues the previous one, so a later folder contains the earlier documents plus its own changes.

| Practice | Topic | Where | What is inside |
| --- | --- | --- | --- |
| P02 | OS introduction, kernels and process lifecycle | Course site | Submitted as the online worksheet |
| P03 | Hotel booking domain and UML workshop | [P03/hotel-booking](P03/hotel-booking) | Requirements R1–R5, design notes, 5 UML diagrams, the app in Python |
| P04 | Refactor a reservation design | [P04/hotel-booking](P04/hotel-booking) | The app split into a package, 8 unit tests, requirement R6, diagram "Classes - after" |
| P05 | Hotel domain and context boundaries | [P05/hotel-booking](P05/hotel-booking) | Quality scenarios S1–S6, four contexts with their words, rules and borders, diagram "Context map". Code unchanged from P04 |
| P06 | Modular-monolith architecture review | [P06/hotel-booking](P06/hotel-booking) | The code moved into four modules (rooms, reservations, payments, notifications), 3 architecture checks with import-linter, ADR-001, diagram "Modules" |
| P07 | Capacity and API design studio | [P07/hotel-booking](P07/hotel-booking) | Capacity estimate, OpenAPI contract, HTTP API (FastAPI) with 4 API tests, PostgreSQL in Docker, the seven checked requests |
| P08 | Cache and scale experiment | [P08/hotel-booking](P08/hotel-booking) | GET /stats, a Redis cache for the search with TTL and invalidation, 2 cache tests, the measured experiment, ADR-002 |
| P09 | Protect the last seat | [P09/hotel-booking](P09/hotel-booking) | The double booking reproduced over HTTP, four repairs compared, an exclusion constraint in PostgreSQL, 2 concurrency tests, ADR-003 |
| P10 | Bounded async processing | [P10/hotel-booking](P10/hotel-booking) | Confirmation emails sent from a bounded queue by a background worker, four queue counters on GET /stats, a drain on shutdown, 3 queue tests, ADR-004 |
| P11 | Request failure and safe retry | [P11/hotel-booking](P11/hotel-booking) | The Idempotency-Key header: a retried booking gets the first answer, a reused key gets 422; one transaction for the key and the booking; a retry helper with backoff, jitter and a deadline; ADR-005 |
| P12 | Read replica and read-your-writes | [P12/hotel-booking](P12/hotel-booking) | A streaming replica in Docker Compose; searches and GET /reservations/{id} read the replica; for 5 s after a write the cookie hotel-wrote-at sends that client to the primary; fallback to the primary when the replica is down; Hotel-Read-From header; lag measured; ADR-006 |
| P12b | Two-phase commit across two databases | [P12b/hotel-booking](P12b/hotel-booking) | A payments database in Docker Compose; a booking takes a deposit of 120 EUR a night; the booking and the deposit commit together with PREPARE TRANSACTION, a decisions table and COMMIT PREPARED; 402 and 503; a crash between the phases finished by hand; ADR-007 |
| P12c | Outbox, saga and version vectors | [P12c/hotel-booking](P12c/hotel-booking) | The confirmation as an outbox row, a relay to a Redis Streams broker and an email service that skips repeats; the booking as a saga (hold, charge at a card company, confirm) with compensation and recovery at start; an in-tray for stuck runs; special requests with a version vector and kept clashes; ADR-008 |
| P13 | Service-boundary design studio | [P13/hotel-booking](P13/hotel-booking) | No code changes: an inventory of every store and who writes it, one change followed through three architectures, owners and the one shared table, an event and a call each broken once, a scorecard against S1-S7, ADR-009 (Notifications becomes its own service) |
| P14 | Extract one service (interpretation of the brief) | [P14/hotel-booking](P14/hotel-booking) | The note as a written contract (JSON Schema) with tests on both sides; notification_service.py with its own database; the gate HOTEL_EMAILS_IN_APP; a migration plan with cutover and rollback, rehearsed: 5 notes, 5 emails, none twice; ADR-010 |
| P15 | Reliable queue lab (interpretation, on the app's Redis Streams broker) | [P15/hotel-booking](P15/hotel-booking) | Acknowledgement and redelivery traced; bounded retries with growing waits; poison notes moved to notes.dead without blocking the notes behind; a replay tool and runbook; failure matrix; ADR-011 |
| P16 | Log and consumer groups (interpretation; Kafka simulated) | [P16/hotel-booking](P16/hotel-booking) | A two-partition log lab with keys, offsets and two groups; a reporting service as a second consumer group with its own database; stop, catch-up, replay and rebuild without double counting; ADR-012 broker choice |
| P17 | Reservation saga and transactional outbox (interpretation) | [P17/hotel-booking](P17/hotel-booking) | Saga state diagram with compensation, the outbox transactions statement by statement, every crash window hit by a switch and finished by a restart, the exactly-once claim with its boundary (the email twice only in W5) |
| P18 | Resilience lab (interpretation) | [P18/hotel-booking](P18/hotel-booking) | A slow card company (HOTEL_CARD_SECONDS); deadline, retry budget, circuit breaker and bulkhead around it, a rate limit on bookings (429); three runs compared; failure matrix; no money lost in any run; ADR-013 |
| P19 | CQRS read model and a versioned message (interpretation) | [P19/hotel-booking](P19/hotel-booking) | The reporting service answers reads (GET /occupancy with lastNote); write accepted vs read behind, measured; contract 1.1 adds the optional roomType, old and new notes in one log, compatibility tests; rebuild from the log |
| P20 | Event store and data product (interpretation) | [P20/hotel-booking](P20/hotel-booking) | The front desk's stays as an event store on PostgreSQL: replay, snapshot, a conflicting append from two desks refused, a read-time upcaster, a rebuilt projection; ADR-014 storage per context; occupancy data-product contract with retention and privacy |
| P21 | Architecture specification and threat model (interpretation) | [P21/hotel-booking](P21/hotel-booking) | C4 context, containers and components; connector contract table; decisions traced to S1-S7; STRIDE threat model; T1 (cancelling a guessed booking) shown on P20 and closed by a manage token, expected vs actual; contract 2.0.0; ADR-015 |
| P22 | Compatible release and migration rehearsal (interpretation) | [P22/hotel-booking](P22/hotel-booking) | The manage token released as expand (1.8.0, optional) then contract (2.0.0, required); contract diff between versions; a canary rolled back at its 1% threshold, then promoted; token key rotation; an audit record of every change; runbook |
| P23 | Telemetry, load and controlled failure | [P23/hotel-booking](P23/hotel-booking) | A request log with trace ids and pending confirmations on /stats; an experiment card run locally: 10 bookings in a minute with a 5-second mail server; expected vs observed vs limitation; a proposed latency threshold |
| P24 | Carbon, capacity and optimization report | [P24/hotel-booking](P24/hotel-booking) | The course's A, B and homework recomputed (0.034, 0.022, 0.0321 kg CO2e per successful booking); the hotel's one app vs split per booking; assumptions labelled; a conditional recommendation |
| P25 | Fitness functions and team-boundary review | [P25/hotel-booking](P25/hotel-booking) | Six fitness functions with owner, frequency and failure response; four run by tools/fitness.py (one shown failing on purpose); ownership map; one ambiguous responsibility resolved |
| P26 | Emerging-trend investigation and responsibility clinic | [P26/hotel-booking](P26/hotel-booking) | An AI assistant drafting guest-support replies: three sources (OWASP LLM Top 10, EU AI Act Art. 50, NIST AI 600-1) with their limits, risks, open legal questions, a reviewed synthetic-data pilot with exit plan |
| P27 | Portfolio completion and peer architecture review | [P27/hotel-booking](P27/hotel-booking) | The portfolio map with evidence kinds; the final-room rule traced from requirement to fitness function; a self-review that found S4 read as met while it is half met - corrected; a review sheet for the classmate; the first roadmap |
| P28 | Final architecture defense | [P28/hotel-booking](P28/hotel-booking) | The three required scenarios run by one script (final room, lost reply, notification failure) with recorded output and curl steps; individual defense note; roadmap with owners and triggers |

## How to run

Python 3.10 or newer, standard library only.

P03:

```bash
cd P03/hotel-booking
python3 hotel_booking.py          # demo: 9 lines
python3 hotel_booking.py --race   # two guests book the same room at once: double booking
```

P04:

```bash
cd P04/hotel-booking
python3 -m unittest -v            # 8 tests
python3 main.py                   # the same 9 demo lines as P03
python3 main.py --race            # the race still double-books
```

P06 (also checks the borders between the modules):

```bash
cd P06/hotel-booking
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
python3 -m pip install import-linter
python3 -m unittest -v            # 8 tests
lint-imports                      # Contracts: 3 kept, 0 broken.
python3 main.py
python3 main.py --race
```

P07 (HTTP API on http://localhost:5080, PostgreSQL in Docker):

```bash
cd P07/hotel-booking
docker compose up -d                       # PostgreSQL 18 with the rooms and reservations tables
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
python3 -m pip install -r requirements.txt
python3 -m unittest -v                     # 12 tests: 8 behaviour + 4 API
lint-imports                               # Contracts: 3 kept, 0 broken.
python3 main.py                            # the API; docs/api-check.md lists the requests to send
python3 main.py --demo                     # the nine demo lines
```

P08 (Redis cache for the search):

```bash
cd P08/hotel-booking
docker compose up -d                       # PostgreSQL and Redis
python3 -m pip install -r requirements.txt
python3 -m unittest -v                     # 14 tests: 8 behaviour + 6 API
lint-imports
python3 tools/run_experiment.py            # the whole experiment of docs/cache-experiment.md (empties the database)
```

P09 (the booking rule protected by PostgreSQL):

```bash
cd P09/hotel-booking
docker compose down -v && docker compose up -d   # a fresh database with the exclusion constraint
python3 -m unittest -v                     # 16 tests: 8 behaviour + 8 API
lint-imports
python3 main.py --race                     # the list store: "Only one guest has R7."
python3 tools/race_experiment.py           # Steps 1-7 of docs/interleaving.md (empties the database)
```

P10 (confirmation emails from a bounded queue):

```bash
cd P10/hotel-booking
docker compose up -d
python3 -m unittest -v                     # 19 tests: 8 behaviour + 11 API
lint-imports
HOTEL_EMAIL_SECONDS=1 python3 main.py      # a slow mail server; Ctrl+C drains the queue
python3 tools/burst.py                     # second terminal: 30 bookings, then GET /stats
python3 tools/queue_experiment.py          # all measurements of docs/queue-trace.md (app stopped; empties the database)
```

P11 (a booking that is safe to retry):

```bash
cd P11/hotel-booking
docker compose down -v && docker compose up -d   # a fresh database with the idempotency_keys table
python3 -m unittest -v                     # 23 tests
lint-imports
python3 main.py                            # then, in a second terminal, the same booking twice:
curl -s -w "\n%{http_code}\n" -X POST -H "Content-Type: application/json" -H "Idempotency-Key: k-7f3a" --data @docs/requests/maya-r7.json http://localhost:5080/reservations
python3 tools/retry_experiment.py          # all scenarios of docs/retry-trace.md (app stopped; empties the database)
```

P12 (a read replica, and a guest who always sees her own booking):

```bash
cd P12/hotel-booking
docker compose down -v && docker compose up -d --wait   # the primary, the replica and Redis
python3 -m unittest -v                     # 27 tests
lint-imports
docker compose exec db psql -U hotel -d hotel -c "SELECT state, sync_state FROM pg_stat_replication;"
python3 main.py                            # then, in a second terminal:
docker compose exec replica psql -U hotel -d hotel -c "SELECT pg_wal_replay_pause();"
curl -i -c cookies.txt -X POST -H "Content-Type: application/json" --data @docs/requests/maya-r8.json http://localhost:5080/reservations
curl -i -b cookies.txt http://localhost:5080/reservations/R101   # Hotel-Read-From: primary, 200
curl -i http://localhost:5080/reservations/R101                  # Hotel-Read-From: replica, 404
docker compose exec replica psql -U hotel -d hotel -c "SELECT pg_wal_replay_resume();"
python3 tools/replica_experiment.py        # all measurements of docs/replica-lag.md (app stopped; empties both databases)
```

P12b (a deposit in a second database, committed with two-phase commit):

```bash
cd P12b/hotel-booking
docker compose down -v && docker compose up -d --wait   # db, replica, payments, Redis
python3 -m unittest -v                     # 31 tests
lint-imports
docker compose exec payments psql -U hotel -d payments -c "SHOW max_prepared_transactions;"   # 10
python3 tools/commit_cost.py               # docs/two-phase-cost.md
python3 main.py                            # then, in a second terminal:
curl -i -X POST -H "Content-Type: application/json" --data @docs/requests/maya-r8.json http://localhost:5080/reservations   # 201
curl -i -X POST -H "Content-Type: application/json" --data @docs/requests/ali-r7.json http://localhost:5080/reservations    # 402
docker compose exec payments psql -U hotel -d payments -c "SELECT * FROM accounts ORDER BY guest_email;"
python3 tools/two_phase_experiment.py      # all experiments of docs/two-databases.md (app stopped; empties the databases)
```

Crash between the phases by hand: start the app with `HOTEL_CRASH_BETWEEN_PHASES=1 python3 main.py`, book, then read `SELECT * FROM decisions;` on the hotel database and finish with `COMMIT PREPARED 'booking-R...'` on db and `COMMIT PREPARED 'payment-R...'` on payments. At the end `SELECT count(*) FROM pg_prepared_xacts` must be 0 on both.

P12c (an outbox, a saga, and a clash you can see):

```bash
cd P12c/hotel-booking
docker compose down -v && docker compose up -d --wait   # db, replica, payments, cache, broker
python3 -m unittest -v                     # 45 tests
lint-imports
python3 main.py                            # then, in a second terminal:
curl -i -X POST -H "Content-Type: application/json" --data @docs/requests/maya-r7.json http://localhost:5080/reservations   # 201 R101
curl -i -X POST -H "Content-Type: application/json" --data @docs/requests/ali-r7.json http://localhost:5080/reservations    # 402
curl -i -X PUT -H "Content-Type: application/json" --data @docs/requests/maya-late-checkout.json http://localhost:5080/reservations/R101/special-request   # 200
curl -i -X PUT -H "Content-Type: application/json" --data @docs/requests/front-desk-extra-bed.json http://localhost:5080/reservations/R101/special-request # 409 EditClash
docker compose exec db psql -U hotel -d hotel -c "SELECT id, reservation_id, sent FROM outbox; SELECT * FROM saga_runs;"
python3 tools/saga_experiment.py           # all experiments of docs/outbox-trace.md, saga-trace.md, clash-report.md (app stopped; empties the databases)
```

Crash switches: `HOTEL_CRASH_BEFORE_MARK=1` (the relay stops between publish and mark) and `HOTEL_CRASH_AFTER_CHARGE=1` (the app stops after the card company took the deposit). The in-tray: `SELECT reservation_id, state, outcome, note FROM saga_runs WHERE state NOT IN ('done', 'compensated');`

P13 (which part, if any, becomes its own service):

```bash
cd P13/hotel-booking
docker compose down -v && docker compose up -d --wait
python3 -m unittest -v                     # 45 tests, the same code as P12c
python3 tools/boundary_experiment.py       # the evidence of docs/service-boundaries.md (app stopped; empties the databases)
```

Read in this order: `docs/service-boundaries.md`, `docs/scorecard.md`, `docs/adr-009-notifications-service.md`, the draw.io page "Service boundaries".

P14 (Notifications moved out, step by step):

```bash
cd P14/hotel-booking
docker compose down -v && docker compose up -d --wait   # now with notify-db on port 5435
python3 -m unittest -v                     # 49 tests (4 contract tests)
lint-imports
python3 tools/extraction_experiment.py     # cutover, service down, service release, rollback (app stopped; empties the databases)
# by hand, after the cutover in docs/migration-plan.md:
HOTEL_EMAILS_IN_APP=0 python3 main.py      # terminal 1
python3 notification_service.py            # terminal 2
curl -i -X POST -H "Content-Type: application/json" --data @docs/requests/maya-r7.json http://localhost:5080/reservations
docker compose exec notify-db psql -U notify -d notifications -c "SELECT * FROM emails;"
```

P15 (acknowledgement, redelivery, poison notes):

```bash
cd P15/hotel-booking
docker compose down -v && docker compose up -d --wait
python3 -m unittest -v                     # 55 tests (6 queue tests)
python3 tools/poison_experiment.py         # cases A-E of docs/delivery-trace.md (app stopped; empties the databases)
docker compose exec broker redis-cli XADD notes '*' note x       # with the app running: a poison entry
python3 tools/replay_dead.py               # list notes.dead; --replay after the cause is fixed
```

P16 (two consumer groups on one log):

```bash
cd P16/hotel-booking
docker compose down -v && docker compose up -d --wait   # now with report-db on port 5436
python3 -m unittest -v                     # 58 tests
python3 tools/log_lab.py                   # the two-partition log lab (needs only the broker)
python3 tools/groups_experiment.py         # email and reporting groups, stop, replay, rebuild (app stopped; empties the databases)
python3 reporting_service.py               # by hand, next to python3 main.py
docker compose exec broker redis-cli XINFO GROUPS notes
docker compose exec report-db psql -U report -d reporting -c "SELECT * FROM nights ORDER BY night, room;"
```

P17 (every crash window of one booking):

```bash
cd P17/hotel-booking
docker compose down -v && docker compose up -d --wait
python3 -m unittest -v                     # 58 tests
python3 tools/crash_window_experiment.py   # W2, W4, W6, W5 of docs/crash-windows.md (app stopped; empties the databases)
HOTEL_CRASH_AFTER_SEND=1 python3 main.py   # by hand: book once, start again normally, count the emails
```

P18 (a slow card company, and the guards):

```bash
cd P18/hotel-booking
docker compose down -v && docker compose up -d --wait
python3 -m unittest -v                     # 65 tests (7 resilience tests)
python3 tools/resilience_experiment.py     # three runs of docs/resilience-trace.md (app stopped; empties the databases)
HOTEL_CARD_SECONDS=5 python3 main.py       # by hand: book a few times, then
curl -s http://localhost:5080/stats        # cardCompanyGuards: the breaker opens after 3 slow calls
```

P19 (write side and read side):

```bash
cd P19/hotel-booking
docker compose down -v && docker compose up -d --wait
python3 -m unittest -v                     # 69 tests
python3 tools/projection_experiment.py     # docs/cqrs-read-model.md (app stopped; empties the databases; uses ../../P18 as the old producer)
python3 main.py & python3 reporting_service.py &
curl -s http://localhost:5081/occupancy    # the read side, with lastNote
HOTEL_REPORT_PAUSED=1 python3 reporting_service.py   # reads answer, the projection stands still
```

P20 (the front desk's event store):

```bash
cd P20/hotel-booking
docker compose down -v && docker compose up -d --wait   # db now also runs db/stays.sql
python3 -m unittest -v                     # 77 tests (8 event store tests)
python3 tools/event_store_lab.py           # docs/event-store-trace.md (empties only stay_events and stay_snapshots)
docker compose exec db psql -U hotel -d hotel -c "SELECT stream, version, type, schema FROM stay_events ORDER BY stream, version;"
```

P21 (specification, threat model, the manage token):

```bash
cd P21/hotel-booking
docker compose down -v && docker compose up -d --wait
python3 -m unittest -v                     # 84 tests (7 token tests)
python3 tools/threat_demo.py               # T1 against P20 and P21 (app stopped; empties the databases; uses ../../P20)
python3 main.py                            # then by hand:
curl -s -X POST -H "Content-Type: application/json" --data @docs/requests/maya-r7.json http://localhost:5080/reservations   # note manageToken
curl -i -X DELETE http://localhost:5080/reservations/R101                                   # 403
curl -i -X DELETE -H "Reservation-Token: <manageToken>" http://localhost:5080/reservations/R101   # 204
```

P22 (releasing the token without breaking old clients):

```bash
cd P22/hotel-booking
python3 -m pip install -r requirements.txt  # pyyaml is new
docker compose down -v && docker compose up -d --wait
python3 -m unittest -v                     # 92 tests (8 release tests)
python3 tools/contract_diff.py docs/contracts/history/openapi-1.7.0.yaml docs/contracts/history/openapi-1.8.0.yaml   # compatible
python3 tools/contract_diff.py docs/contracts/history/openapi-1.8.0.yaml docs/contracts/history/openapi-2.0.0.yaml   # BREAKING
python3 tools/rollout_experiment.py        # expand, canary rolled back, contract, key rotation (app stopped; empties the databases)
HOTEL_TOKEN_MODE=optional python3 main.py  # by hand: an old client's DELETE without a token gets 204, and is in audit_log
docker compose exec db psql -U hotel -d hotel -c "SELECT * FROM audit_log ORDER BY id;"
```

P23 (telemetry and a controlled failure):

```bash
cd P23/hotel-booking
docker compose down -v && docker compose up -d --wait
python3 -m unittest -v                     # 95 tests
python3 tools/telemetry_experiment.py      # the experiment card of docs/telemetry-experiment.md (about 70 s; empties the databases)
curl -s -H "X-Request-Id: my-trace-1" -i http://localhost:5080/stats   # with python3 main.py running: the trace id comes back
```

P24 (carbon per successful booking):

```bash
cd P24/hotel-booking
python3 tools/carbon.py                    # every number of docs/carbon-report.md
python3 -m unittest test_carbon -v         # the course's worked numbers
```

P25 (fitness functions):

```bash
cd P25/hotel-booking
docker compose up -d --wait
python3 tools/fitness.py                   # F1-F4: PASS, FAIL or NOT RUN; exit code 1 on any FAIL
```

P26 and P27 (documents only: technology assessment; portfolio map, review sheet, roadmap) - nothing new to run.

P28 (final defense - the three scenarios):

```bash
cd P28/hotel-booking
python3 tools/defense_demo.py              # final room, lost reply, notification failure (about 15 s; empties the databases)
```

The whole stack in containers - the servers and the three Python services (app on :5080, reporting on :5081):

```bash
cd P28/hotel-booking
docker compose --profile app up -d --build --wait
curl -s http://localhost:5080/stats; curl -s http://localhost:5081/occupancy
HOTEL_SLOW_STEP=0.5 docker compose --profile app up -d app                     # an experiment switch: app restarts with it
HOTEL_EMAILS_IN_APP=0 docker compose --profile app --profile notify up -d      # P14: emails from the notification service
docker compose --profile app --profile notify down -v                         # stop everything, empty the databases
bash stack-check.sh                                                           # all of it checked: 21 PASS/FAIL lines (empties the databases)
```

The tests and tools start their own main.py on :5080: stop the app container first (`docker compose --profile app stop app reporting`).

## Documents in each project

| File | Content |
| --- | --- |
| `docs/requirements.md` | Requirements with a check and a proof line from the program output |
| `docs/design-notes.md` | Answers for each step of the practice |
| `docs/quality-scenarios.md` | P05: stakeholders and six measurable quality scenarios |
| `docs/contexts.md` | P05: the hotel's words, four contexts, rule owners and what crosses each border |
| `docs/adr-001-modular-monolith.md` | P06: the decision to build one app with four modules |
| `docs/capacity.md` | P07: the capacity estimate |
| `docs/openapi.yaml` | P07: the API contract (open it in editor.swagger.io) |
| `docs/api-check.md` | P07: seven requests against PostgreSQL and the restart check |
| `docs/cache-experiment.md` | P08: measurements with and without the cache, the stale result, the hot key |
| `docs/adr-002-cache-availability.md` | P08: the decision to cache the search in Redis |
| `docs/interleaving.md` | P09: the double booking statement by statement, and the four repairs with their costs |
| `docs/adr-003-booking-concurrency.md` | P09: the decision to enforce the booking rule with an exclusion constraint |
| `docs/queue-trace.md` | P10: the email inside the request, an unbounded queue, a bounded queue, shutdown, what is still lost |
| `docs/adr-004-notification-concurrency.md` | P10: the decision to send confirmations from a bounded queue |
| `docs/retry-trace.md` | P11: a lost reply, the same key twice, a reused key, simultaneous attempts, the retry helper |
| `docs/adr-005-idempotent-booking.md` | P11: the decision to make a booking safe to retry with an Idempotency-Key |
| `docs/replica-lag.md` | P12: how far behind the replica runs, and what stopping it does |
| `docs/adr-006-read-replica.md` | P12: which reads go to the replica, and the 5-second read-your-writes window |
| `docs/two-databases.md` | P12b: one booking in two databases - one after the other, promises first, a crash between the phases |
| `docs/two-phase-cost.md` | P12b: what two-phase commit costs |
| `docs/adr-007-two-phase-commit.md` | P12b: the decision to commit a booking and its deposit with two-phase commit |
| `docs/outbox-trace.md` | P12c: the email lost by P12b, then the outbox with a stopped broker and a crash before the mark |
| `docs/saga-trace.md` | P12c: the booking saga, a crash after the charge, a stuck refund and the in-tray |
| `docs/clash-report.md` | P12c: three edits of one special request and the version vector |
| `docs/adr-008-sagas-and-one-database.md` | P12c: which jobs are sagas and which stay inside one database |
| `docs/service-boundaries.md` | P13: what runs, one change three ways, who owns what, what fails with what |
| `docs/scorecard.md` | P13: staying one app, taking Payments out, taking Notifications out, scored against S1-S7 |
| `docs/adr-009-notifications-service.md` | P13: Notifications becomes its own service |
| `docs/notification-contract.md` | P14: the BookingConfirmed contract and how it may change |
| `docs/migration-plan.md` | P14: the extraction step by step, with cutover and rollback |
| `docs/extraction-trace.md` | P14: the rehearsal and the failure sequence |
| `docs/adr-010-extract-notifications.md` | P14: extract behind a gate, with a way back |
| `docs/delivery-trace.md` | P15: publish, consume, effect, ack; a crash before the ack; poison notes; replay |
| `docs/queue-failure-matrix.md` | P15: every failure on the email path, lost or duplicated |
| `docs/dead-letter-runbook.md` | P15: the recovery rule for notes.dead |
| `docs/adr-011-bounded-retry-dead-letters.md` | P15: bounded retries, then dead letters |
| `docs/partition-offset-trace.md` | P16: partitions, offsets, two groups, replay and rebuild |
| `docs/adr-012-broker-choice.md` | P16: Redis Streams, Kafka or a work queue |
| `docs/saga-states.md` | P17: the saga's states, compensation and the notify states |
| `docs/outbox-transaction-trace.md` | P17: the confirm, relay and email transactions, statement by statement |
| `docs/crash-windows.md` | P17: W1-W7 and the bounded exactly-once claim |
| `docs/resilience-trace.md` | P18: a slow card company with and without the guards |
| `docs/resilience-failure-matrix.md` | P18: what each guard does in each state of the card company |
| `docs/adr-013-guards-around-the-card-company.md` | P18: the guards and the rate limit |
| `docs/cqrs-read-model.md` | P19: the read/write diagram, lag seen, consistency rationale |
| `docs/event-store-trace.md` | P20: replay, snapshot, conflicting append, upcaster, rebuilt projection |
| `docs/adr-014-storage-per-context.md` | P20: which storage each bounded context uses |
| `docs/data-product-occupancy.md` | P20: the occupancy data product: contract, retention, privacy |
| `docs/architecture-spec.md` | P21: C4 views, connector contracts, decisions traced to requirements |
| `docs/threat-model.md` | P21: STRIDE threats and the T1 demonstration |
| `docs/adr-015-manage-token.md` | P21: changing a booking needs its manage token |
| `docs/migration-runbook.md` | P22: expand, canary, contract, rollback thresholds, key rotation, audit |
| `docs/contract-test-evidence.md` | P22: the contract diff and the compatibility tests |
| `docs/telemetry-experiment.md` | P23: experiment card, telemetry table, expected vs observed |
| `docs/carbon-report.md` | P24: energy and CO2e per successful booking, assumptions, recommendation |
| `docs/fitness-functions.md` | P25: fitness-function catalog, evidence, ownership map |
| `docs/technology-assessment-ai-replies.md` | P26: AI-drafted support replies: evidence, risks, pilot or not |
| `docs/portfolio.md` | P27: the map of the whole portfolio, with the kind of evidence behind each decision |
| `docs/review-sheet.md` | P27: self-review rehearsal and the sheet for a classmate |
| `docs/roadmap.md` | P27-P28: next items with owners, evidence and triggers |
| `docs/defense-scenarios.md` | P28: the three scenario cards with recorded output |
| `docs/defense-note.md` | P28: individual defense note (for the student to complete) |
| `docs/diagrams.drawio` | UML diagrams. Open at app.diagrams.net (File → Open from → Device). Pages: Use cases, Classes, Sequence - book, Sequence - cancel, Activity - book; P04 adds Classes - after; P05 adds Context map; P06 adds Modules |
