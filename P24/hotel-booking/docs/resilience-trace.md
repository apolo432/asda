# A slow card company, with and without the guards

> P18 on the course site is a short brief: "inject a slow dependency and compare deadline, retry budget, circuit breaker, bulkhead and rate-limit behaviour; produce a resilience failure matrix and bounded recovery evidence". Here the slow dependency is the card company (HOTEL_CARD_SECONDS), and the guards are in `hotel_booking/api_resilience.py`. Executed (Linux, Python 3.13, PostgreSQL 16, Redis 7).

From one run of `python tools/resilience_experiment.py`: 60 bookings in 4 seconds (15 a second), each for its own room and night, while a searcher asks for free rooms every 250 ms. After each run a normal start finishes every saga, and the money is checked: a Confirmed booking must have exactly 120 taken, any other none.

| Run | Answers | Booking wait | Slowest search | Charges that reached the card company | Money wrong |
|---|---|---|---|---|---|
| No guards, card 5 s | 60 × 201 | median 5.0 s, slowest 7.4 s; the last answer after 11.3 s | 2370 ms | 60 | none |
| Guards, card 5 s | 49 × 503 DepositUnconfirmed, 11 × 429 | median 0.01 s, slowest 1.04 s | 28 ms | 0 | none: 49 runs compensated at the next start |
| Guards, card 0.3 s | 49 × 201, 11 × 429 | median 0.32 s, slowest 0.37 s | 32 ms | 49 | none |

What each guard did in the second run (GET /stats, cardCompanyGuards): 5 calls were made, all 5 passed the 1 s deadline, 7 retries were allowed by the budget, the breaker opened and then refused 97 calls (bookings and the refunds of their compensation) without touching the card company, and the bulkhead refused 3 while 5 abandoned calls still held its slots.

## What this shows

- Without guards a slow card company is everybody's problem: every booking waits for it, the server's threads fill up, and a search that touches no card company at all waited 2.4 s.
- With guards a slow card company is the bookings' problem only: searches stayed under 30 ms, and no request waited more than about one deadline.
- The price is real: a card company that is slow but working turned 60 slow successes into 49 fast failures. The deadline (1 s) must stay well above the card company's normal answer time; at 0.3 s the guards cost nothing (third run).
- Bounded recovery: every failed booking was left compensating with a refund owed, and the next start voided the charges that never landed. No money was lost or taken twice in any run.

```text
## HOTEL_RESILIENCE=0, HOTEL_CARD_SECONDS=5: 60 bookings in 4 s

  answers: {'201': 60}
  booking wait: median 5.02 s, slowest 7.35 s; all answered after 11.3 s
  searches during the burst: 32, median 6 ms, slowest 2369 ms
  charge requests that reached the card company: 60
  normal restart: 0 runs finished (Counter())
  saga_runs: {'done': 60}; Confirmed 60; money wrong for: none

## HOTEL_RESILIENCE=1, HOTEL_CARD_SECONDS=5: 60 bookings in 4 s

  answers: {'429 TooManyRequests': 11, '503 DepositUnconfirmed': 49}
  booking wait: median 0.01 s, slowest 1.04 s; all answered after 4.0 s
  searches during the burst: 16, median 7 ms, slowest 30 ms
  charge requests that reached the card company: 0
  GET /stats, cardCompanyGuards: {'calls': 98, 'made': 5, 'retries': 7, 'deadlineExceeded': 5, 'refusedOpen': 97, 'refusedFull': 3, 'breaker': 'open'}
  normal restart: 49 runs finished (Counter({'compensated': 49}))
  saga_runs: {'compensated': 49}; Confirmed 0; money wrong for: none

## HOTEL_RESILIENCE=1, HOTEL_CARD_SECONDS=0.3: 60 bookings in 4 s

  answers: {'201': 49, '429 TooManyRequests': 11}
  booking wait: median 0.32 s, slowest 0.37 s; all answered after 4.2 s
  searches during the burst: 17, median 8 ms, slowest 32 ms
  charge requests that reached the card company: 49
  GET /stats, cardCompanyGuards: {'calls': 49, 'made': 49, 'retries': 0, 'deadlineExceeded': 0, 'refusedOpen': 0, 'refusedFull': 0, 'breaker': 'closed'}
  normal restart: 0 runs finished (Counter())
  saga_runs: {'done': 49}; Confirmed 49; money wrong for: none
```
