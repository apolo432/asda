# Failure matrix: the email path

> P15 on the course site is a short brief: "observe acknowledgement, redelivery and poison-message recovery with a RabbitMQ demo or an equivalent queue; bound retries; route a poison message to a dead-letter path; document safe replay". Here the queue is the hotel app's own broker (Redis Streams, P12c), and these results were executed, not simulated. A live RabbitMQ run is left to the reader; the table below maps every step to RabbitMQ.

| Failure | Where it happens | What the system does | Lost? | Duplicated? | Evidence |
|---|---|---|---|---|---|
| App dies after the booking commits, before the relay publishes | booking app | the outbox row stays unsent; the relay publishes it after the restart | no | no | P12c, docs/outbox-trace.md |
| Relay dies after publishing, before marking sent | booking app | published again after the restart: two entries, one note id | no | the entry, not the email | P12c, docs/outbox-trace.md |
| Broker stopped | broker | the relay and the consumer wait and try every second; no attempt is counted | no | no | P12c, P13 |
| Consumer dies before its transaction commits | email service | nothing recorded; the entry is handed back after the restart | no | no | the transaction rolls back |
| Consumer dies after the commit, before XACK | email service | handed back; the emails table says it was handled; skipped | no | no | case B |
| Consumer dies after sending, before the commit | email service | handed back; not recorded, so sent again | no | the email, once more | the one window left (docs/extraction-trace.md) |
| Hotel or notification database down | email service | infrastructure error: no attempt counted, the loop waits | no | no | test_queue.py |
| Entry that is not a note | broker content | 4 attempts with growing waits, then notes.dead; the notes behind it go on | kept in notes.dead | no | case C |
| Mail server refuses one email | mail server | 4 attempts, then notes.dead; nothing recorded as sent | kept in notes.dead | no | case D |
| Replay of a note that was already emailed | person or tool | skipped by the emails table | no | no | case E |

Recovery rule: docs/dead-letter-runbook.md.
