# A booking that is safe to retry

All output below comes from one run of `python tools/retry_experiment.py` (Linux, Python 3.13, PostgreSQL 16, Redis 7). Every POST shows the Idempotency-Key it carried, the status and body it got back, and what PostgreSQL held afterwards.

```text
## Step 1 · The bug: Maya's reply is lost and she presses Book again, with no key

First attempt (the reply never reaches her phone)  (key: no key, room R7)
  201 {"id":"R101","status":"Confirmed","notificationFailed":false}
Retry  (key: no key, room R7)
  409 {"title":"Unavailable","status":409,"detail":"The room is booked for at least one night of this stay."}
  reservations:     R101 Maya R7 Confirmed
  idempotency_keys: none

## Steps 3-4 · The same two attempts with an Idempotency-Key

First attempt  (key: k-7f3a, room R7)
  201 {"id":"R101","status":"Confirmed","notificationFailed":false}
Retry  (key: k-7f3a, room R7)
  201 {"id":"R101","status":"Confirmed","notificationFailed":false}
  the same answer, byte for byte: True
  reservations:     R101 Maya R7 Confirmed
  idempotency_keys: k-7f3a -> R101

## Step 5 · The same key on a different request

Same key, Maya now asks for R8  (key: k-7f3a, room R8)
  422 {"title":"IdempotencyKeyReused","status":422,"detail":"This key was used for a different request."}
  reservations:     R101 Maya R7 Confirmed
  idempotency_keys: k-7f3a -> R101

## A refused booking leaves no key behind

Omar asks for R7 on Maya's nights  (key: k-omar-1, room R7)
  409 {"title":"Unavailable","status":409,"detail":"The room is booked for at least one night of this stay."}
  reservations:     R101 Maya R7 Confirmed
  idempotency_keys: k-7f3a -> R101

## Two attempts with the same key at the same moment (HOTEL_SLOW_STEP=1)

  first:  201 {"id":"R101","status":"Confirmed","notificationFailed":false}
  second: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}  (it waited on the key until the first committed: 1.0 s in all)
  reservations:     R101 Maya R7 Confirmed
  idempotency_keys: k-7f3a -> R101

## Step 6 · The retry helper: backoff with full jitter and a 10-second deadline

  attempts at (ms): 0, 57, 201, 600, 1076, 2001, 4082, 6487, 7265, 8021
  gave up after 10 attempts, 8.0 s, with the last error: 503 Service Unavailable
```

## What each scenario shows

| Scenario | What it proves |
|---|---|
| Step 1, no key | The bug: the retry of a booking that was saved gets 409 for Maya's own room. The hotel holds R101 for her; her phone says the room is taken. |
| Steps 3-4, same key twice | The retry gets the same 201, byte for byte, and one reservation exists. The key row points at R101. |
| Step 5, same key, R8 | A key reused for a different request answers 422 IdempotencyKeyReused and books nothing: the stored hash differs. |
| Refused booking with a key | Omar's 409 rolled the transaction back, so his key k-omar-1 is not stored: a later attempt is free to try again. |
| Same key at the same moment | The second INSERT of the key waited for the first transaction, then found the key and answered the same 201. Still one reservation. |
| Step 6, retry helper | Waits grow from 100 ms towards the 3200 ms ceiling, each one random below its ceiling (full jitter), and the loop stops before the 10-second deadline instead of after a fixed number of tries. |

Retry only what may succeed next time: a timeout, a lost connection, a 503. Never a 400 or a 422: the request is wrong and stays wrong.
