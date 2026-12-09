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
| `docs/diagrams.drawio` | UML diagrams. Open at app.diagrams.net (File → Open from → Device). Pages: Use cases, Classes, Sequence - book, Sequence - cancel, Activity - book; P04 adds Classes - after; P05 adds Context map; P06 adds Modules |
