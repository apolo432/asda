# Telemetry, load and controlled failure (P23)

The course's P23 is set on a lab-seat app; here the same card is applied to the hotel. The run below is local and synthetic: one app on localhost, invented guests, no shared or production service.

## Experiment card

| Item | Value |
|---|---|
| Question | Does a booking stay accepted - and fast - while its confirmation email is delayed, and is the email still sent? |
| Environment | one booking app on localhost:5080; PostgreSQL 16, Redis 7 on the same Linux machine; Python 3.13 |
| Workload | 10 booking attempts over 60 s, one every 6 s; 8 different stays, then 2 that overlap stays already booked; one guest (Ali) whose card holds less than the deposit |
| Controlled failure | every email takes 5 s (HOTEL_EMAIL_SECONDS=5), local mail server simulation only |
| Expected (hypothesis) | 201 for the 7 stays guests can pay for, 402 for Ali, 409 for the 2 overlaps; booking answers well under 1 s; each confirmation pending for about 5 s, then sent; 0 rooms sold twice |
| Stop condition | any 5xx; any pair of confirmed bookings sharing a room and a night; pending confirmations still above 0 forty seconds after the last attempt |
| Reset and cleanup | `docker compose down -v` before; the app stopped after; `docker compose down -v` again to drop the data |
| Run by | `python tools/telemetry_experiment.py` |

## Telemetry table

| Kind | Name | Where | Answers |
|---|---|---|---|
| metric | latency of POST /reservations (ms) | the request log, field `ms` | is booking fast while email is slow? |
| metric | pendingNotifications.count and .oldestSeconds | GET /stats (P23) | how many confirmations are owed, and for how long |
| log field | `status` | the request log | 201 / 402 / 409 per attempt |
| trace id | `trace`, from the caller's X-Request-Id (p23-01 ... p23-10), echoed in the answer | the request log, the response header | follow one attempt from the client to the server |
| business check | confirmed bookings sharing a room and a night | SQL on reservations | the final-room rule held - a metric cannot prove it, this check can |

The log line holds no name, email or body - only method, path, status, time and trace id (test_telemetry.py checks it).

## Expected, observed, limitation

| Check | Expected | Observed | Limitation |
|---|---|---|---|
| Answers | 7 × 201, 1 × 402, 2 × 409 | 7 × 201 (R101-R108 without R104), 402 for Ali, 409 for both overlaps | 10 requests are a rehearsal, not a capacity claim |
| Booking latency | well under 1 s | median 26 ms, slowest 66 ms (the first request) | one machine, no network; the median of 10 says little about a tail |
| Confirmation while the mail server is slow | pending about 5 s, then sent | pending count 1 at 0.3 s after each accepted booking, 0 before the next attempt 6 s later; 7 emails sent | sampled every 6 s - the exact pending time was not measured |
| Final room | 0 pairs | 0 pairs, 7 confirmed | only 10 requests; the race itself is covered by P09's tests |
| Stop condition | not hit | not hit: no 5xx, no double sale, nothing pending at the end | - |

## Proposed threshold (homework)

| Proposal | Value | Must be approved by | Dashboard question |
|---|---|---|---|
| POST /reservations latency | 95th percentile under 500 ms, over 5 minutes | the hotel's operations manager, because it sets what guests are promised and what staff are woken for - not the developers alone | "Are guests waiting too long to be told yes or no?" |
| Oldest pending confirmation | under 10 minutes (the P25 fitness function) | the same, with marketing | "Is any guest still without a confirmation email?" |

Both are proposals: the 26 ms observed here is one local rehearsal, not data to set a target from.

```text
## 10 booking attempts over 60 s; every email takes 5 s (HOTEL_EMAIL_SECONDS=5)

  p23-01  R7 Nov 12-14  -> 201 R101             66 ms
  p23-02  R8 Nov 12-13  -> 201 R102             26 ms
  p23-03  R7 Nov 15-16  -> 201 R103             29 ms
  p23-04  R8 Nov 20-21  -> 402 DepositDeclined     26 ms
  p23-05  R8 Nov 24-25  -> 201 R105             30 ms
  p23-06  R7 Nov 18-19  -> 201 R106             22 ms
  p23-07  R8 Nov 27-28  -> 201 R107             27 ms
  p23-08  R7 Nov 22-23  -> 201 R108             28 ms
  p23-09  R7 Nov 13-15  -> 409 Unavailable       8 ms
  p23-10  R8 Nov 12-13  -> 409 Unavailable       9 ms

  latency, all 10: median 26 ms, slowest 66 ms; accepted 7: median 28 ms

  pending confirmations (GET /stats), sampled 0.3 s after each attempt and then every second:
    t=  0.3 s  count 1  oldest 0.2 s
    t=  6.3 s  count 1  oldest 0.3 s
    t= 12.3 s  count 1  oldest 0.3 s
    t= 18.3 s  count 0  oldest None s
    t= 24.3 s  count 1  oldest 0.3 s
    t= 30.3 s  count 1  oldest 0.3 s
    t= 36.3 s  count 1  oldest 0.3 s
    t= 42.4 s  count 1  oldest 0.3 s
    t= 48.4 s  count 0  oldest None s
    t= 54.4 s  count 0  oldest None s
    t= 60.1 s  count 0  oldest None s

  the request log, as the app wrote it (one line per request; POSTs only):
    {"ts": "2026-12-10T11:33:14.857+00:00", "trace": "p23-01", "method": "POST", "path": "/reservations", "status": 201, "ms": 63.2}
    {"ts": "2026-12-10T11:33:20.825+00:00", "trace": "p23-02", "method": "POST", "path": "/reservations", "status": 201, "ms": 23.7}
    {"ts": "2026-12-10T11:33:26.836+00:00", "trace": "p23-03", "method": "POST", "path": "/reservations", "status": 201, "ms": 27.3}
    {"ts": "2026-12-10T11:33:32.839+00:00", "trace": "p23-04", "method": "POST", "path": "/reservations", "status": 402, "ms": 23.5}
    {"ts": "2026-12-10T11:33:38.852+00:00", "trace": "p23-05", "method": "POST", "path": "/reservations", "status": 201, "ms": 27.9}
    {"ts": "2026-12-10T11:33:44.851+00:00", "trace": "p23-06", "method": "POST", "path": "/reservations", "status": 201, "ms": 20.6}
    {"ts": "2026-12-10T11:33:50.863+00:00", "trace": "p23-07", "method": "POST", "path": "/reservations", "status": 201, "ms": 24.7}
    {"ts": "2026-12-10T11:33:56.873+00:00", "trace": "p23-08", "method": "POST", "path": "/reservations", "status": 201, "ms": 25.7}
    {"ts": "2026-12-10T11:34:02.858+00:00", "trace": "p23-09", "method": "POST", "path": "/reservations", "status": 409, "ms": 5.7}
    {"ts": "2026-12-10T11:34:08.866+00:00", "trace": "p23-10", "method": "POST", "path": "/reservations", "status": 409, "ms": 6.0}

  emails sent: 7
  final-room check: 7 confirmed, 0 pairs of confirmed bookings sharing a room and a night
  cleanup: the app stopped; run docker compose down -v to drop the experiment's data
```
