# Cache experiment: the free-room search

PostgreSQL is the source of truth. Redis keeps copies of search answers for 30 seconds.

All results below come from one run of `python tools/run_experiment.py` (Docker running, the app not started).
"No cache" uses `python main.py --no-cache`: the cache keeps no copies, so every search asks PostgreSQL and counts as a miss.

## Measurements

1,000 searches for 12–14 Nov, one after another, with the measurement tool. Times from one laptop.

| Run | Searches | Database queries | Cache hits | Cache misses | Average | p95 |
|---|---|---|---|---|---|---|
| No cache | 1,000 | 2,000 | 0 | 1,000 | 2.6 ms | 3.1 ms |
| Cache-aside, TTL 30 s | 1,000 | 2 | 999 | 1 | 1.4 ms | 1.8 ms |

S1 asks for p95 ≤ 1 second: both runs meet it, with two rooms and one user at a time.
The cache removes 1,998 of 2,000 database queries. With 40 rooms it would remove 39,960 of 40,000.

## Stale result (Step 5, before invalidation)

Run with `python main.py --no-invalidation`, from an empty database and an empty cache, all four requests within 30 seconds.

1. Search 12–14 Nov: 200, R7 and R8 (a miss: the answer is cached for 30 s).
2. Maya books R7 for 12–14 Nov: 201 R101.
3. Search again: 200, R7 and R8. STALE: R7 is booked.
4. Omar asks for R7 for 13–15 Nov: 409 Unavailable. Booking reads PostgreSQL, not the cache, so the booking rule still holds.

## After invalidation (Step 6)

The same four requests with `python main.py`, from an empty database and an empty cache.

1. Search 12–14 Nov: 200, R7 and R8.
2. Maya books R7 for 12–14 Nov: 201 R101. The booking raises `availability:version`.
3. Search again: 200, only R8. The new version makes a new key, so the search missed and asked PostgreSQL: the answer is fresh.
4. Omar asks for R7 for 13–15 Nov: 409 Unavailable.

## Hot key and the next bottleneck (Step 7)

- 1,000 searches for 31 Dec–2 Jan: 2 database queries, 999 hits, 1 miss. One key, `availability:v1:2026-12-31:2027-01-02`, answered almost every search: that is a hot key.
- After Maya booked R7 for 31 Dec–2 Jan (201 R102), the next New Year search answered only R8 and Redis showed a new key `availability:v2:2026-12-31:2027-01-02` next to the old `v1` key, which disappears when its 30 seconds are over.
- In a busy sale every booking throws the copy away, so the next search asks PostgreSQL again.
- Searches now cost Redis, not PostgreSQL. What is left for PostgreSQL is POST /reservations: 3 questions per booking, and they must be exact. Two bookings for R7 at the same moment can still both pass the check: that is the next bottleneck, P09.
