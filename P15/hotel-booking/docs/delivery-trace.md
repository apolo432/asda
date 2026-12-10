# Delivery trace: acknowledgement, redelivery and poison notes

> P15 on the course site is a short brief: "observe acknowledgement, redelivery and poison-message recovery with a RabbitMQ demo or an equivalent queue; bound retries; route a poison message to a dead-letter path; document safe replay". Here the queue is the hotel app's own broker (Redis Streams, P12c), and these results were executed, not simulated. A live RabbitMQ run is left to the reader; the table below maps every step to RabbitMQ.

From one run of `python tools/poison_experiment.py` (Linux, Python 3.13, PostgreSQL 16, Redis 7). Full output at the end.

## The life of one note

| # | Step | Where | Evidence (case A) |
|---|---|---|---|
| 1 | publish | the relay: XADD notes | XLEN notes 1 |
| 2 | consume | the email service: XREADGROUP email, or XCLAIM for a note whose wait is over | entry handed over, attempt 1 |
| 3 | effect | one transaction: INSERT emails (note id) + send the email | emails: 9001 R101 |
| 4 | acknowledge | XACK notes email | pending 0 |

The deduplication record (step 3) and the acknowledgement (step 4) are two separate writes in two systems. A crash between them is case B.

## What was run

| Case | What happened | Result |
|---|---|---|
| A · normal | published, consumed, recorded, acknowledged | one email, pending 0 |
| B · crash before the ack | HOTEL_CRASH_BEFORE_ACK=1: R102's email recorded and sent, the process stopped before XACK; pending 1 | after the restart the entry was claimed again: "Note 9002 again: already handled, no second email." - one email, pending 0 |
| C · poison entry | `XADD notes * note x` - not a note at all | attempts at 0.0, 0.6, 1.6, 3.6 s after it arrived (waits 500, 1000, 2000 ms), then notes.dead. R103's note, published behind it, was emailed at once: no head-of-line blocking |
| D · refused email | HOTEL_EMAIL_REFUSE=R104: the mail server refused Omar's email | 4 attempts in 3.6 s, then notes.dead; no row in emails, so nothing was recorded as sent. Cause removed, `tools/replay_dead.py --replay`: one email for R104 |
| E · replay of a handled note | note 9001 put into notes.dead and replayed | "Note 9001 again: already handled, no second email." |

## The same steps in RabbitMQ

| Here (Redis Streams) | RabbitMQ |
|---|---|
| XADD notes | basic.publish to an exchange, routed to a queue |
| XREADGROUP email (consumer hotel) | basic.consume with manual acknowledgement |
| XACK | basic.ack |
| pending entry handed back after a crash | an unacked message is requeued when the channel closes, with redelivered = true |
| times_delivered from XPENDING | x-delivery-count (quorum queues) or a retry header |
| notes.dead | a dead-letter exchange (x-dead-letter-exchange) and its queue, after basic.reject with requeue = false |
| growing wait between attempts (500, 1000, 2000 ms) | retry queues with a message TTL that dead-letter back to the work queue |

```text
## A · A normal note

  [   1.3 s] POST docs/requests/maya-r7.json: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}
  [   1.6 s] app: Email for R101 sent (note 9001).
  outbox: [(9001, 'R101', True)]
  emails: [(9001, 'R101')]
  broker: XLEN notes 1, pending 0, XLEN notes.dead 0

## B · The consumer dies after the email and before the ack

  [   2.9 s] POST docs/requests/nora-r8.json: 201 {"id":"R102","status":"Confirmed","notificationFailed":false}
  [   3.2 s] app: Email for R102 sent (note 9002).
  [   3.2 s] app: HOTEL_CRASH_BEFORE_ACK: entry 1796825006646-0 is handled and not acknowledged - stopping now.
  outbox: [(9001, 'R101', True), (9002, 'R102', True)]
  emails: [(9001, 'R101'), (9002, 'R102')]
  broker: XLEN notes 2, pending 1 1796825006646-0 1796825006646-0 hotel 1, XLEN notes.dead 0
  [   3.9 s] app: Note 9002 again: already handled, no second email.
  outbox: [(9001, 'R101', True), (9002, 'R102', True)]
  emails: [(9001, 'R101'), (9002, 'R102')]
  broker: XLEN notes 2, pending 0, XLEN notes.dead 0

## C · A poison entry, and a note behind it

  [   5.5 s] XADD notes * note x (not a note): 1796825009064-0
  [   5.8 s] POST docs/requests/nora-r7.json: 201 {"id":"R103","status":"Confirmed","notificationFailed":false}
  [   5.5 s] app: Entry 1796825009064-0 failed (attempt 1 of 4): entry 1796825009064-0 is not a note: ['note']
  [   6.1 s] app: Entry 1796825009064-0 failed (attempt 2 of 4): entry 1796825009064-0 is not a note: ['note']
  [   6.1 s] app: Email for R103 sent (note 9003).
  [   7.1 s] app: Entry 1796825009064-0 failed (attempt 3 of 4): entry 1796825009064-0 is not a note: ['note']
  [   9.1 s] app: Dead-lettered entry 1796825009064-0 after 4 attempts: entry 1796825009064-0 is not a note: ['note']
  outbox: [(9001, 'R101', True), (9002, 'R102', True), (9003, 'R103', True)]
  emails: [(9001, 'R101'), (9002, 'R102'), (9003, 'R103')]
  broker: XLEN notes 4, pending 0, XLEN notes.dead 1

## D · The mail server refuses one guest's email

  [  10.4 s] POST docs/requests/omar-r8-december.json: 201 {"id":"R104","status":"Confirmed","notificationFailed":false}
  [  10.7 s] app: Entry 1796825014093-0 failed (attempt 1 of 4): the mail server refused the email for R104
  [  11.3 s] app: Entry 1796825014093-0 failed (attempt 2 of 4): the mail server refused the email for R104
  [  12.3 s] app: Entry 1796825014093-0 failed (attempt 3 of 4): the mail server refused the email for R104
  [  14.3 s] app: Dead-lettered entry 1796825014093-0 after 4 attempts: the mail server refused the email for R104
  outbox: [(9001, 'R101', True), (9002, 'R102', True), (9003, 'R103', True), (9004, 'R104', True)]
  emails: [(9001, 'R101'), (9002, 'R102'), (9003, 'R103')]
  broker: XLEN notes 5, pending 0, XLEN notes.dead 2

  python tools/replay_dead.py
  1796825012717-0  note x  attempts 4  reason: entry 1796825009064-0 is not a note: ['note']
  1796825017909-0  note 9004  attempts 4  reason: the mail server refused the email for R104

  the cause fixed (the app started without HOTEL_EMAIL_REFUSE), then:
  python tools/replay_dead.py --replay
  1796825012717-0  note x  attempts 4  reason: entry 1796825009064-0 is not a note: ['note']
     not a note: left in notes.dead for a person
  1796825017909-0  note 9004  attempts 4  reason: the mail server refused the email for R104
     replayed as 1796825020350-0
  [  16.9 s] app: Email for R104 sent (note 9004).
  outbox: [(9001, 'R101', True), (9002, 'R102', True), (9003, 'R103', True), (9004, 'R104', True)]
  emails: [(9001, 'R101'), (9002, 'R102'), (9003, 'R103'), (9004, 'R104')]
  broker: XLEN notes 6, pending 0, XLEN notes.dead 1

## E · A replay of a note that was already emailed

  note 9001 put into notes.dead by hand: 1796825023120-0
  1796825012717-0  note x  attempts 4  reason: entry 1796825009064-0 is not a note: ['note']
     not a note: left in notes.dead for a person
  1796825023120-0  note 9001  attempts 4  reason: put here by hand for the experiment
     replayed as 1796825023426-0
  [  19.9 s] app: Note 9001 again: already handled, no second email.
  outbox: [(9001, 'R101', True), (9002, 'R102', True), (9003, 'R103', True), (9004, 'R104', True)]
  emails: [(9001, 'R101'), (9002, 'R102'), (9003, 'R103'), (9004, 'R104')]
  broker: XLEN notes 7, pending 0, XLEN notes.dead 1
```
