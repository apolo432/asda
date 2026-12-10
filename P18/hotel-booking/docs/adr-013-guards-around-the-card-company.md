# ADR-013: the card company behind a deadline, a retry budget, a circuit breaker and a bulkhead; bookings rate-limited

## Status

Accepted, 10 December 2026 (P18). Interpretation of the P18 brief on the hotel project.

## Context

The booking waits for the card company (P13: it is in the booking's failure domain). Made 5 s slow, it made every booking wait 5-7 s, filled the server's threads and slowed a search that never touches it to 2.4 s (docs/resilience-trace.md).

## Decision

- Deadline 1 s per call. A call past it is Unavailable for the booking; the call itself is left to finish.
- Retry budget: one retry per call, only while retries stay under 20% of calls.
- Circuit breaker: open after 3 failures in a row, for 10 s; then one trial call.
- Bulkhead: at most 5 calls in flight, abandoned ones included.
- Rate limit: 10 bookings a second, bursts of 10; the rest get 429 with Retry-After: 1.
- All on by default; HOTEL_RESILIENCE=0 turns them off. Their counters are on GET /stats (cardCompanyGuards).

## Consequences

- A slow or dead card company no longer slows the rest of the hotel: searches stayed under 30 ms, every booking was answered within about 1 s.
- A card company that is only slow now fails bookings that would have succeeded: 49 of 49 admitted in the 5 s run. The deadline must be reviewed against the card company's real answer times; if they are often above 1 s, raise it.
- Each 503 leaves a refund owed; the run is finished at the next start, as since P12c. Until then the guest may see a pending charge that is voided.
- The rate limit is per app process: two instances let through twice as much.

## Rejected

- Retry without a budget: when the card company is struggling, retries double its load.
- A longer deadline (5 s): every booking would still hold a thread for 5 s when the card company is slow.
- Queueing bookings when the bulkhead is full: guests would wait anyway, just in a different place.
