# How far behind the replica runs

Measured with `python tools/replica_experiment.py` (Linux, Python 3.13, PostgreSQL 16, primary and replica on one machine). On the user's laptop the project runs PostgreSQL 18 in Docker; the numbers will differ, the pattern will not.

| Moment | replay_lag | bytes_behind |
| --- | --- | --- |
| Nothing happening | 1 ms | 0 |
| Straight after inserting 200 000 rows | 150 ms (old) | 32 085 016 |
| One second later | 125 ms | 0 |

Three bursts took 99, 118 and 88 ms until the replica had the last row.

Straight after a large write I trust bytes_behind: it is the distance the replica still has to replay right now. replay_lag is the lag of the last change the replica confirmed, so at that moment it describes the past.

So a read sent to the replica within about 100 ms of a large write can miss it, and a read within a millisecond or two of a single booking can too.

## When a machine stops

- Experiment 1, replica stopped: reads answered from the primary (Hotel-Read-From: primary), and a booking took 6.5 ms as usual. The replica is not needed for a booking.
- Experiment 2, every commit waits for the replica (synchronous_commit = remote_apply), replica stopped: Ali's booking got no answer in 10 s. The COMMIT waited in SyncRep, and nobody could see his booking (count 0). When the replica came back the commit completed (count 1): Ali has a booking he was never told about. P11's Idempotency-Key makes his retry safe.

| Setting | Time per single-row commit (30 commits) |
| --- | --- |
| Do not wait for the replica (local) | 0.18 - 0.73 ms, median 0.25 ms |
| Wait until the replica has it on disk (on) | 0.31 - 0.76 ms, median 0.42 ms |
| Wait until the replica has applied it (remote_apply) | 0.54 - 1.19 ms, median 0.86 ms |

Both servers are on one machine, so the wait is short here. Between two cities it adds a network round trip to every booking.

## The whole run

```text
## Step 1 · The replica streams

  primary, pg_stat_replication: state streaming, sync_state async
  replica, pg_is_in_recovery(): True
  replica, INSERT INTO rooms: cannot execute INSERT in a read-only transaction

## Step 2 · How far behind

  nothing happening:                    replay_lag     1.0 ms   bytes_behind            0
  straight after 200 000 rows:          replay_lag   149.9 ms   bytes_behind   32 085 016
  one second later:                     replay_lag   124.7 ms   bytes_behind            0
  three bursts, until the replica had the last row: 99 ms, 118 ms, 88 ms

## Steps 3-4 · The replica is paused; Maya books and refreshes

  POST docs/requests/maya-r7.json: 201 R101 in 16.4 ms   Set-Cookie: hotel-wrote-at=1796823552916; HttpOnly; Max-Age=5; Path=/; SameSite=lax
  Omar reads R101 (no cookie): 200, Hotel-Read-From: replica  {"id":"R101","room":"R7","checkIn":"2026-11-12","checkOut":"2026-11-14","status":"Confirmed"}
  replica: SELECT pg_wal_replay_pause()
  POST docs/requests/maya-r8.json: 201 R102 in 9.2 ms   Set-Cookie: hotel-wrote-at=1796823553447; HttpOnly; Max-Age=5; Path=/; SameSite=lax
  Maya refreshes, with the cookie: 200, Hotel-Read-From: primary  {"id":"R102","room":"R8","checkIn":"2026-11-12","checkOut":"2026-11-14","status":"Confirmed"}
  Maya on her laptop, no cookie: 404, Hotel-Read-From: replica  {"title":"NotFound","status":404,"detail":"There is no reservation R102."}
  Maya again 5.2 s later, cookie expired: 404, Hotel-Read-From: replica  {"title":"NotFound","status":404,"detail":"There is no reservation R102."}
  replica: SELECT pg_wal_replay_resume()
  Maya on her laptop, after resume: 200, Hotel-Read-From: replica  {"id":"R102","room":"R8","checkIn":"2026-11-12","checkOut":"2026-11-14","status":"Confirmed"}

## Step 5, experiment 1 · Stop the replica

  replica stopped
  Omar reads R101: 200, Hotel-Read-From: primary  {"id":"R101","room":"R7","checkIn":"2026-11-12","checkOut":"2026-11-14","status":"Confirmed"}
  POST docs/requests/nora-r7.json: 201 R103 in 6.5 ms   Set-Cookie: hotel-wrote-at=1796823559289; HttpOnly; Max-Age=5; Path=/; SameSite=lax
  replica started

## Step 5, experiment 2 · Every commit waits for the replica, then the replica stops

  sync_state: sync
  POST docs/requests/nora-r8.json: 201 R104 in 11.1 ms   Set-Cookie: hotel-wrote-at=1796823560844; HttpOnly; Max-Age=5; Path=/; SameSite=lax
  Omar reads it straight away (no cookie): 200, Hotel-Read-From: replica  {"id":"R104","room":"R8","checkIn":"2026-11-20","checkOut":"2026-11-22","status":"Confirmed"}
  replica stopped
  while it waits, pg_stat_activity: wait_event SyncRep, state active, query COMMIT
  Ali's bookings while it waits: 0
  POST docs/requests/ali-r7.json: 000 - in 10010.0 ms
  replica started
  Ali's bookings now: 1

## What one single-row commit cost (30 commits each)

  do not wait for the replica (local):     0.18 - 0.73 ms (median 0.25 ms)
  until the replica has it on disk (on):   0.31 - 0.76 ms (median 0.42 ms)
  until the replica applied it (remote_apply): 0.54 - 1.19 ms (median 0.86 ms)

  put back, sync_state: async

## What the app printed when the replica was stopped

  The replica did not answer (terminating connection due to administrator command); reading from the primary.
```
