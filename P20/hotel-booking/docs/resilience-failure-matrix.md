# Resilience failure matrix: the card company

> P18 on the course site is a short brief: "inject a slow dependency and compare deadline, retry budget, circuit breaker, bulkhead and rate-limit behaviour; produce a resilience failure matrix and bounded recovery evidence". Here the slow dependency is the card company (HOTEL_CARD_SECONDS), and the guards are in `hotel_booking/api_resilience.py`. Executed (Linux, Python 3.13, PostgreSQL 16, Redis 7).

| The card company is | Deadline (1 s) | Retry budget (20%) | Circuit breaker (3 failures, 10 s) | Bulkhead (5 in flight) | Rate limit (10/s) | The guest is told | Recovery |
|---|---|---|---|---|---|---|---|
| answering normally (0.3 s) | never reached | nothing to retry | stays closed | never full | refuses the excess | 201, or 429 for the excess | none needed |
| slow (5 s) | ends every call at 1 s | a few retries, then dry | opens after 3 failures; calls fail at once | fills with abandoned calls | as above | 503 DepositUnconfirmed within about 1 s | next start voids the charge (c-R...) |
| down (refuses connections) | not reached: fails in ms | a few retries, then dry | opens after 3 failures | not the limit | as above | 503 DepositUnconfirmed at once | next start voids or refunds |
| back after being down | - | refills with calls | after 10 s one trial call; success closes it | empties | as above | 201 again | the compensating runs finish at the next start |
| answering, but slower than the deadline only sometimes | cuts the slow ones | retries some of them | opens only on 3 in a row | rarely full | as above | mostly 201, some 503 | as above |

Without the guards (HOTEL_RESILIENCE=0) every row is "wait as long as it takes": correct, but the slow card company decides how fast the whole hotel answers.

What the guards never do: take money twice or lose it. Every call carries the request id made once in step 1 of the saga (c-R101), and a 503 always leaves a refund owed (P12c), which voids a charge that arrives late.
