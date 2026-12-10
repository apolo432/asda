# The extraction, rehearsed

> P14 on the course site is a short brief: "plan an incremental extraction with a clear contract and recovery path; produce a service contract, a failure sequence and a migration plan". The steps below are my interpretation of that brief on the hotel project, continuing ADR-009 from P13.

From one run of `python tools/extraction_experiment.py` (Linux, Python 3.13, PostgreSQL 16, Redis 7; the notification service's database ran as a database on the local payments server instead of its own Docker service). The full output is at the end.

| Phase | What happened | Evidence |
|---|---|---|
| Before | The app sent the email for R101 itself | note 9001 by the booking app; emails in the hotel database: 9001 |
| Cutover | Record copied (1 row), app restarted with HOTEL_EMAILS_IN_APP=0, service started | note 9002 (R102) by the notification service; its database holds 9001 and 9002 |
| Service down | Nora booked R103: 201 in 20 ms; the note was published and waited in the broker | note 9003 sent by the service as soon as it started again |
| Email release | The service was restarted; GET /stats answered 200 five times meanwhile, same booking-app process | note 9004 (R104) by the new service process |
| Rollback | Service stopped, record copied back (3 rows), app restarted with the gate at 1 | note 9005 (R105) by the booking app; no earlier note came back |
| Total | 5 notes, 5 emails | sent twice: none |

## The failure sequence

```mermaid
sequenceDiagram
    participant Guest
    participant App as Booking app
    participant DB as Hotel database
    participant Broker
    participant NS as Notification service
    participant NDB as Its database
    Note over NS: stopped (crash or release)
    Guest->>App: POST /reservations (Nora, R7)
    App->>DB: hold, charge, confirm R103 + outbox note 9003 (one commit)
    App-->>Guest: 201 R103 - nothing waited for emails
    App->>Broker: relay publishes note 9003, then marks it sent
    Note over Broker: 9003 waits, unread by the group email
    NS->>Broker: started again: XREADGROUP
    Broker-->>NS: note 9003
    NS->>NDB: INSERT emails (9003) - first time, so send
    NS->>NS: send Nora's email
    NS->>Broker: XACK 9003
```

If the service dies after sending and before the INSERT commits, the note is handed over again and the email can go out twice: the one window left, the same as P12c.

```text
## 1 · Before: the app sends the emails (HOTEL_EMAILS_IN_APP=1)

  POST docs/requests/maya-r7.json: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}  (53 ms)
  booking app (HOTEL_EMAILS_IN_APP=1): Email for R101 sent (note 9001).
  emails in the hotel database: [9001]; in the notification service's database: none

## 2 · Cutover

  python tools/move_emails.py --to-service: emails: 1 in the hotel database, 1 copied to the notification service
  booking app: Emails: sent by the notification service (HOTEL_EMAILS_IN_APP=0).
  POST docs/requests/nora-r8.json: 201 {"id":"R102","status":"Confirmed","notificationFailed":false}  (41 ms)
  notification service: Email for R102 sent (note 9002).
  emails in the hotel database: [9001]; in the notification service's database: [9001, 9002]

## 3 · The notification service is down while a guest books

  notification service stopped
  POST docs/requests/nora-r7.json: 201 {"id":"R103","status":"Confirmed","notificationFailed":false}  (20 ms)
  outbox: [(9001, True), (9002, True), (9003, True)]
  broker: XLEN notes = 3; the email group has not read note 9003 yet
  notification service: Email for R103 sent (note 9003).

## 4 · An email release: the notification service restarts, the booking API keeps answering

  while the service was being replaced, GET /stats answered [200, 200, 200, 200, 200]; the booking app's process is the same one (yes)
  POST docs/requests/omar-r8-december.json: 201 {"id":"R104","status":"Confirmed","notificationFailed":false}  (15 ms)
  notification service: Email for R104 sent (note 9004).

## 5 · Rollback

  python tools/move_emails.py --back: emails: 4 in the notification service, 3 copied back to the hotel database
  POST docs/requests/maya-r8.json: 201 {"id":"R105","status":"Confirmed","notificationFailed":false}  (41 ms)
  booking app (HOTEL_EMAILS_IN_APP=1): Email for R105 sent (note 9005).
  emails in the hotel database: [9001, 9002, 9003, 9004, 9005]; in the notification service's database: [9001, 9002, 9003, 9004]

## Every email sent, by whom

  note 9001 (R101): booking app (HOTEL_EMAILS_IN_APP=1)
  note 9002 (R102): notification service
  note 9003 (R103): notification service
  note 9004 (R104): notification service
  note 9005 (R105): booking app (HOTEL_EMAILS_IN_APP=1)

  5 notes, 5 emails; sent twice: none
```
