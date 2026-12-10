# Crash windows of one booking

> P17 on the course site is a short brief: "model reserve, bill and notify states with compensation; write the booking change and its outbox record in one local transaction and trace the relay's crash windows; replay through an idempotent consumer and explain the bounded exactly-once-effect claim". The hotel app has had the saga and the outbox since P12c; P17 traces them window by window. Executed (Linux, Python 3.13, PostgreSQL 16, Redis 7).

From one run of `python tools/crash_window_experiment.py`; each window was hit with its switch, then the app was started normally. Full output at the end.

| Window | Between | Switch | Left behind | After the restart | Lost? | Twice? |
|---|---|---|---|---|---|---|
| W1 | hold committed, charge not asked | - (as W2, without the charge) | R Pending, run room_reserved | the start asks the card company under the same c-R | no | no: one request id |
| W2 | charge made, saga not told | HOTEL_CRASH_AFTER_CHARGE | R101 Pending, run room_reserved, c-R101 charged | "Recovery: R101 was room_reserved, now done": charge asked again, answered from the card company's record; Confirmed; one email | no | no: 1 charge |
| W3 | inside the confirm transaction | - | nothing: the transaction rolls back | as W2: the run is still charged | no | no |
| W4 | note published, not marked sent | HOTEL_CRASH_BEFORE_MARK | note 9002 sent = false, already in the broker | published again; "Note 9002 again: already handled" | no | the entry, not the email |
| W5 | email sent, its record not committed | HOTEL_CRASH_AFTER_SEND | emails has no 9004 | handed back, not recorded, so **sent again** | no | **yes: R104 emailed twice** |
| W6 | email recorded, entry not acknowledged | HOTEL_CRASH_BEFORE_ACK | emails 9003, entry pending | "Note 9003 again: already handled" | no | no |
| W7 | the broker's disk is lost | - | notes not yet read are gone; the outbox says sent | nothing re-sends them | **yes** | no |

At the end of the run: 4 reservations Confirmed, 4 runs done, 1 charge each, 1 outbox note each, 1 row in emails each - and 5 emails sent: R104 twice (W5).

## The exactly-once claim, with its boundary

- Exactly once, inside the hotel database: a confirmed reservation has exactly one note (UNIQUE (reservation_id, event)) and its email exactly one row in emails (the primary key). Replays and redeliveries do not change these (W4, W6, P15 case E).
- Exactly once, at the card company: one charge per reservation, because every attempt carries the same request id and the card company answers a repeat from its record (W2).
- At least once, for the email itself: the mail server is outside every transaction. A crash in W5 sends it twice. Closing W5 would need the mail provider to deduplicate by a message id we send (most providers accept an idempotency key or a Message-ID) - an outside contract, not something our database can promise.
- Not even at least once, if the broker's disk is lost (W7): the outbox already says sent. A repair would compare outbox with emails and re-publish what has no row (a reconciliation job; not built).

```text
## W2 · after the charge, before the saga records it

  POST docs/requests/maya-r7.json: no answer (RemoteDisconnected)
  app (HOTEL_CRASH_AFTER_CHARGE=1): HOTEL_CRASH_AFTER_CHARGE: c-R101 is charged and the run still says room_reserved - stopping now.
  left behind: reservation Pending; saga_runs ('room_reserved', None); outbox []; emails []; charges [('c-R101', 'charge')]
  app (normal start): Recovery: R101 was room_reserved, now done.
  app (normal start): Email for R101 sent (note 9001).
  after the restart: reservation Confirmed; saga_runs ('done', 'Booked'); outbox [(9001, True)]; emails [9001]; charges [('c-R101', 'charge')]

## W4 · after the relay publishes, before it marks sent

  POST docs/requests/nora-r8.json: 201 {"id":"R102","status":"Confirmed","notificationFailed":false}
  app (HOTEL_CRASH_BEFORE_MARK=1): HOTEL_CRASH_BEFORE_MARK: note 9002 is published and not marked sent - stopping now.
  left behind: reservation Confirmed; saga_runs ('done', 'Booked'); outbox [(9002, False)]; emails []; charges [('c-R102', 'charge')]
  app (normal start): Email for R102 sent (note 9002).
  app (normal start): Note 9002 again: already handled, no second email.
  after the restart: reservation Confirmed; saga_runs ('done', 'Booked'); outbox [(9002, True)]; emails [9002]; charges [('c-R102', 'charge')]

## W6 · after the email is recorded, before the ack

  POST docs/requests/nora-r7.json: 201 {"id":"R103","status":"Confirmed","notificationFailed":false}
  app (HOTEL_CRASH_BEFORE_ACK=1): Email for R103 sent (note 9003).
  app (HOTEL_CRASH_BEFORE_ACK=1): HOTEL_CRASH_BEFORE_ACK: entry 1796825311960-0 is handled and not acknowledged - stopping now.
  left behind: reservation Confirmed; saga_runs ('done', 'Booked'); outbox [(9003, True)]; emails [9003]; charges [('c-R103', 'charge')]
  app (normal start): Note 9003 again: already handled, no second email.
  after the restart: reservation Confirmed; saga_runs ('done', 'Booked'); outbox [(9003, True)]; emails [9003]; charges [('c-R103', 'charge')]

## W5 · after the email is sent, before its record commits

  POST docs/requests/omar-r8-december.json: 201 {"id":"R104","status":"Confirmed","notificationFailed":false}
  app (HOTEL_CRASH_AFTER_SEND=1): Email for R104 sent (note 9004).
  app (HOTEL_CRASH_AFTER_SEND=1): HOTEL_CRASH_AFTER_SEND: the email for note 9004 is sent and not recorded - stopping now.
  left behind: reservation Confirmed; saga_runs ('done', 'Booked'); outbox [(9004, True)]; emails []; charges [('c-R104', 'charge')]
  app (normal start): Email for R104 sent (note 9004).
  after the restart: reservation Confirmed; saga_runs ('done', 'Booked'); outbox [(9004, True)]; emails [9004]; charges [('c-R104', 'charge')]

## The effects, counted at the end

  reservations: [('R101', 'Confirmed'), ('R102', 'Confirmed'), ('R103', 'Confirmed'), ('R104', 'Confirmed')]
  saga_runs: [('R101', 'done'), ('R102', 'done'), ('R103', 'done'), ('R104', 'done')]
  charges per reservation: [('R101', 1), ('R102', 1), ('R103', 1), ('R104', 1)]
  outbox notes per reservation: [('R101', 1), ('R102', 1), ('R103', 1), ('R104', 1)]
  rows in emails: [(9001, 'R101'), (9002, 'R102'), (9003, 'R103'), (9004, 'R104')]
  emails actually sent, per reservation: {'R101': 1, 'R102': 1, 'R103': 1, 'R104': 2}
```
