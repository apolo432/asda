# Roadmap

Each item: owner (a role), what it must show, and what triggers it. Nothing here is a promise to release or adopt anything.

| # | Item | Owner | Evidence expected | Trigger |
|---|---|---|---|---|
| 1 | Close T2: GET /reservations/{id} answers a full booking only with its manage token; without it, status only | booking team | a threat demo like tools/threat_demo.py: a guessed id reads nothing personal; the P22 runbook used again (expand, canary, contract) | now - S4 is half met (review sheet, finding 4) |
| 2 | A BookingCancelled note, so the occupancy projection drops cancelled nights | booking team (producer), reporting team (consumer) | contract 1.2 with the new event; a rebuild that shows cancelled nights gone; old consumers ignore it (tested) | before anyone uses occupancy for pricing |
| 3 | Close W5: send each email with an idempotency key the mail provider deduplicates by | marketing team | a crash in W5 (HOTEL_CRASH_AFTER_SEND) sends one email, not two | when a provider with that feature is chosen |
| 4 | Expire idempotency keys after a stated time (for example 24 h) | booking team | a test: a key older than the limit starts a new booking; the contract says how long a key is kept | when idempotency_keys grows past what the hotel wants to keep |
| 5 | Tell the guest when the confirmation email is late (notificationFailed or a status field fed by the outbox) | booking team | defense scenario 3 shows the delay to the guest, not only on /stats | if guests ask about missing emails |
| 6 | Run Kafka for real in place of the simulated partitions | reporting team | partition-offset-trace.md repeated on a Kafka cluster; consumer lag measured | a second hotel, or a reader that needs replay beyond the stream's length |

Not planned: AI-drafted support replies for real guests (P26) - only the synthetic-data pilot, after the legal questions in technology-assessment-ai-replies.md are answered.
