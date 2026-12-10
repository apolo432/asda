# ADR-003: Protect the booking rule in the database

- Status: Accepted, 9 December 2026
- Extends ADR-001 (the modular monolith) and ADR-002 (the cache).

## Context
The booking rule is: a room never has two Confirmed reservations covering the
same night. Until P09 the rule lived only in `BookingService.reserve`, which
checks for an overlap and then saves. Two requests at the same moment both read
"no clash", both insert, and the room is double-booked: `tools/race_http.py`
reproduces it on every run, and `docs/interleaving.md` has the trace.
The anomaly is write skew, so Repeatable Read does not stop it, and
`SELECT ... FOR UPDATE` on the reservations does not either: at check time there
is no overlapping row to lock.

## Decision
Enforce the rule in PostgreSQL with an exclusion constraint:

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE reservations
    ADD CONSTRAINT reservations_no_overlap
    EXCLUDE USING gist (
        room WITH =,
        daterange(check_in, check_out, '[)') WITH &&
    ) WHERE (status = 'Confirmed');
```

Keep the pre-check in `BookingService.reserve`: it answers the ordinary case
with a readable `409 Unavailable`. When the constraint fires, the PostgreSQL
store raises `OverlapRejected` and `BookingService` answers the same
`Unavailable`, so a guest never sees a database error. Reservation ids come
from the sequence `reservation_ids`, not from counting rows.

## Alternatives considered
**An in-process lock.** Correct with one instance, useless with two: each
process has its own lock. Step 4 double-booked R7 again across ports 5080 and
5081. Rejected: docs/capacity.md already plans for more than one instance.

**`SELECT ... FOR UPDATE` on a guard row.** Correct, and the right tool when a
rule is too complex for a constraint. Rejected: the losing booking waited
0.91 seconds for a room it could not get, every booking for a room queues
behind the one in front, and every room needs a guard row forever.

**Optimistic version checking.** Correct, and nobody waits (slowest statement
3.9 ms); the loser rolls back and redoes its work. Rejected: it adds a
retry loop to every write path, and still protects only code that remembers to
use it.

**Serializable isolation.** Correct, with no schema change. Rejected for now:
every transaction would have to handle serialization failures and retry.

## Consequences
- The rule holds for every code path that writes a reservation, including psql,
  a future endpoint or a background job: a direct INSERT is refused.
- The store must map SQLSTATE 23P01 on `reservations_no_overlap` to
  `OverlapRejected`; two tests keep this behaviour (16 tests, 3 contracts).
- The constraint covers only a rule inside the `reservations` table.
- Every reservation write also maintains a GiST index; at the capacity in
  docs/capacity.md this does not matter.
- `db/init.sql` and the running database both had to change, because init.sql
  runs only when the database is created.
- The constraint would not switch on while R7 had two Confirmed reservations:
  R102 had to be cancelled first. Any constraint added to live data needs the
  same clean-up.

## When to revisit
- A second rule needs protecting that does not fit in one table.
- Bookings become frequent enough for the GiST index writes to show up in a
  measurement.
- Reservations start being written by more than one service.
