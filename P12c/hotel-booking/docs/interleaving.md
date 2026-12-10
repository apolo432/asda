# The interleaving that double-books R7

All output below comes from one run of `python tools/race_experiment.py`. "Before the repair" means the P09 database with the exclusion constraint dropped.

## What I ran

`tools/race_http.py` sends two `POST /reservations` for room R7, 2026-11-12 to 2026-11-14: Maya first, Omar 0.5 s later. The app runs with `HOTEL_SLOW_STEP=1`, so every booking waits 1 second between the check and the save.

```text
Two bookings for R7, 2026-11-12 to 2026-11-14, sent at the same moment.

Maya -> 201 Created   {"id":"R101","status":"Confirmed","notificationFailed":false}
Omar -> 201 Created   {"id":"R102","status":"Confirmed","notificationFailed":false}

Confirmed reservations for R7 on 12-14 Nov: 2
DOUBLE BOOKED: the room has two confirmed reservations for the same nights.

  id  | room |  check_in  | check_out  |  status
------+------+------------+------------+-----------
 R101 | R7   | 2026-11-12 | 2026-11-14 | Confirmed
 R102 | R7   | 2026-11-12 | 2026-11-14 | Confirmed
(2 rows)
```

## The interleaving, statement by statement

Times are from the start of Maya's request.

| # | Time | Maya's request | Omar's request | What the database holds |
|---|---|---|---|---|
| 1 | 0.0 s | `BEGIN` | | no confirmed reservation for R7 |
| 2 | 0.0 s | overlap check -> 0 | | unchanged |
| 3 | 0.5 s | (waiting: slow step) | `BEGIN` | unchanged |
| 4 | 0.5 s | | overlap check -> 0 | unchanged: Maya has inserted nothing yet |
| 5 | 1.0 s | `INSERT R101` | (waiting: slow step) | R101 exists, uncommitted and invisible to Omar |
| 6 | 1.0 s | `COMMIT` | | R101 is Confirmed and visible to everyone |
| 7 | 1.5 s | | `INSERT R102` | Omar does not check again: his check at row 4 said 0 |
| 8 | 1.5 s | | `COMMIT` | R101 and R102 are both Confirmed for the same nights |

Both requests read "no clash", and both were right when they read it. The bug is the gap between the check (rows 2 and 4) and the save (rows 5 and 7): they are two separate statements, and another request fits between them. Here Maya had even committed before Omar inserted; that does not help, because Omar decided at row 4.

## Which anomaly this is

Write skew: each request reads the same set of rows (the confirmed reservations that overlap the stay), finds it empty, and inserts a different row. It is not a lost update: no row was overwritten.

Repeatable Read does not stop it: it promises that a row you read does not change under you, and no row either request read changed. Serializable does stop it, by aborting one of the two transactions.

## The invariant this breaks

> A room never has two Confirmed reservations covering the same night.

## Why locking the reservation rows cannot fix it

`SELECT ... FOR UPDATE` locks the rows a query returns. At check time the overlap query returns no rows, so there is nothing to lock: you cannot lock a row that does not exist yet. Step 5 therefore locks a guard row, one per room, that always exists.

## The four repairs, and what each one cost

| Repair | Did it stop the double booking? | What it cost, measured |
|---|---|---|
| In-process lock (the list store) | With one instance, yes. With two, no. | Nothing, and it protects nothing once there are two processes: Step 4 double-booked R7 again across ports 5080 and 5081. |
| `SELECT ... FOR UPDATE` on a guard row | Yes | Omar waited **0.91 seconds** at his `FOR UPDATE` for a room he was never going to get. Every booking for a room queues behind the one in front for as long as that transaction lasts. |
| Optimistic version checking | Yes | **Nobody waited**: the slowest statement took 3.9 ms. Both read `version = 0`; Maya's `UPDATE ... WHERE version = 0` matched 0 rows, so she rolled back and did her work a second time. |
| Exclusion constraint | Yes | Covers only a rule inside one table; the app must turn the violation into a readable 409; and it would not switch on until the double booking from Step 4 was cleaned up. |

A rule that several processes must obey has to live in the thing they share: the database.

### Step 3: the lock inside the app (`python main.py --race`)

```text
Maya and Omar both book R7 for 12-14 Nov at the same moment...
Maya: Accepted R101
Omar: Unavailable
Confirmed reservations for R7 on 12-14 Nov: 1
Only one guest has R7.
```

### Step 4: two instances, one database

```text
Maya -> http://localhost:5080   Omar -> http://localhost:5081

Maya -> 201 Created   {"id":"R101","status":"Confirmed","notificationFailed":false}
Omar -> 201 Created   {"id":"R102","status":"Confirmed","notificationFailed":false}

DOUBLE BOOKED: the room has two confirmed reservations for the same nights.
```

### Step 5: `SELECT ... FOR UPDATE` on the guard row

```text
 0.02s  Maya   BEGIN
 0.02s  Maya   SELECT ... FOR UPDATE returned, so Maya holds the lock on R7
 0.03s  Maya   overlap check sees 0
 0.13s  Omar   BEGIN
 0.13s  Omar   SELECT ... FOR UPDATE  ... waiting ...
 1.03s  Maya   INSERT R101
 1.04s  Omar   ... the wait ends, Omar now holds the lock
 1.04s  Maya   COMMIT, which releases the lock
 1.04s  Omar   overlap check sees 1
 1.04s  Omar   refuses: Unavailable

Confirmed reservations for R7: 1
Omar waited 0.91 seconds for a room he was never going to get.
```

### Step 6: optimistic version check

```text
 0.03s  Maya   BEGIN
 0.03s  Maya   reads version = 0   (a plain SELECT: no lock, no wait)
 0.03s  Maya   overlap check sees 0
 0.13s  Omar   BEGIN
 0.13s  Omar   reads version = 0   (the same 0; Omar did not wait either)
 0.13s  Omar   overlap check sees 0
 0.13s  Omar   UPDATE ... WHERE version = 0 matched 1 row, so Omar owns the claim
 0.14s  Omar   INSERT R102
 0.17s  Omar   COMMIT
 1.03s  Maya   UPDATE ... WHERE version = 0 matched 0 rows, so somebody else booked first
 1.04s  Maya   ROLLBACK, then try again
 1.04s  Maya   reads version = 1
 1.04s  Maya   overlap check sees 1
 1.04s  Maya   refuses: Unavailable

Confirmed reservations for R7: 1
Nobody waited for a lock: the slowest statement took 3.9 ms. The request that lost did its work twice instead.
```

## What it took to turn the constraint on

Step 4 left two confirmed reservations for R7, and PostgreSQL refused to add a constraint that the existing rows already break:

```text
ERROR:  could not create exclusion constraint "reservations_no_overlap"
DETAIL:  Key (room, daterange(check_in, check_out, '[)'::text))=(R7, [2026-11-12,2026-11-14)) conflicts with key (room, daterange(check_in, check_out, '[)'::text))=(R7, [2026-11-12,2026-11-14)).
```

After `UPDATE reservations SET status = 'Cancelled' WHERE id = 'R102';` the same `ALTER TABLE` answered `ALTER TABLE`. In a real hotel somebody would have to telephone one of the two guests: the rule was broken for as long as it was not enforced, and those rows are still there.

A direct `INSERT` in psql, with the app not involved, is refused too:

```text
ERROR:  conflicting key value violates exclusion constraint "reservations_no_overlap"
DETAIL:  Key (room, daterange(check_in, check_out, '[)'::text))=(R7, [2026-11-13,2026-11-15)) conflicts with existing key (room, daterange(check_in, check_out, '[)'::text))=(R7, [2026-11-12,2026-11-14)).
```

The race, repaired (fresh database, two instances):

```text
Maya -> 201 Created   {"id":"R101","status":"Confirmed","notificationFailed":false}
Omar -> 409 Conflict  {"title":"Unavailable","status":409,"detail":"The room is booked for at least one night of this stay."}

Confirmed reservations for R7 on 12-14 Nov: 1
CORRECT: one booking was accepted and one was refused.
```

## What I kept

The exclusion constraint, with the pre-check left in front of it. The constraint is the only repair that no code path can forget: a new endpoint, a background job, a migration or an `INSERT` typed into psql all hit it. The pre-check stays so that the ordinary case still answers a clean `409 Unavailable`.
