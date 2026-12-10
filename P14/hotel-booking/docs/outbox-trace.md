# The confirmation that was owed

From one run of `python tools/saga_experiment.py` (Linux, Python 3.13, PostgreSQL 16, Redis 7, all servers on one machine). The full output of Steps 1 and 2 is at the end.

## Step 1: P12b's app, killed after the commit

- Maya booked R7, 12-14 November: 201, R101. /stats: accepted 1, completed 0 - the email was in the queue.
- The app was killed (SIGKILL, the way a crash stops it). After the restart: R101 Confirmed, Maya 260.00, /stats all 0, and eleven seconds later still no email.
- Nothing anywhere recorded that an email was owed: the queue lived only in the app's memory.

## Step 2: the outbox

- With the broker stopped, Maya's booking still answered 201. Note 9001 waited in the outbox (sent = f), and the relay and the email service said the broker did not answer. When the broker came back, the note was published, marked sent, and one email was sent (emails: 9001 R101).
- With HOTEL_CRASH_BEFORE_MARK=1 the app stopped after publishing note 9002 and before marking it. After the restart the relay published 9002 again: the stream has it twice (XLEN 3). The email service sent one email and skipped the second copy: "Note 9002 again: already handled, no second email."
- Publish first, then mark: a crash can repeat a note, never lose it. The email service's table of handled notes is what makes the repeat harmless.

```text
## Step 1 · P12b's app, killed after the commit

  POST docs/requests/maya-r7.json: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}
  /stats: 200 {"searches":0,"databaseQueries":3,"cacheHits":0,"cacheMisses":0,"notificationsAccepted":1,"notificationsRejected":0,"notificationsCompleted":0,"notificationsQueued":0}
  the app was killed
  after the restart, /stats: 200 {"searches":0,"databaseQueries":0,"cacheHits":0,"cacheMisses":0,"notificationsAccepted":0,"notificationsRejected":0,"notificationsCompleted":0,"notificationsQueued":0}
  GET /reservations/R101: 200 {"id":"R101","room":"R7","checkIn":"2026-11-12","checkOut":"2026-11-14","status":"Confirmed"}
  eleven seconds later: no email was sent, and nothing records that one is owed
  hotel database: R101 Confirmed; payments database: Maya 260.00


## Step 2 · The outbox and the relay

  broker stopped
  POST docs/requests/maya-r7.json: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}
  outbox: 9001 R101 sent=f; emails: none
  app: Email service: the broker did not answer - trying again every second.
  app: Relay: the broker did not answer - trying again every second.
  broker started
  app: Email service: the broker did not answer - trying again every second.
  app: Relay: the broker did not answer - trying again every second.
  app: Relay: publishing again.
  app: Email for R101 sent (note 9001).
  app: Email service: reading again.
  outbox: 9001 R101 sent=t; emails: 9001 R101
  POST docs/requests/nora-r7.json: 201 {"id":"R102","status":"Confirmed","notificationFailed":false}
  app: HOTEL_CRASH_BEFORE_MARK: note 9002 is published and not marked sent - stopping now.
  outbox: 9001 R101 sent=t, 9002 R102 sent=f
  app: Email for R102 sent (note 9002).
  app: Note 9002 again: already handled, no second email.
  outbox: 9001 R101 sent=t, 9002 R102 sent=t; emails: 9001 R101, 9002 R102
  broker: XLEN notes = 3

```
