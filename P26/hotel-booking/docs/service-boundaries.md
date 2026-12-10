# Service boundaries

Evidence from one run of `python tools/boundary_experiment.py` on empty databases (Linux, Python 3.13, PostgreSQL 16, Redis 7). The full output is at the end. No code of the app changed in P13.

## What runs today

| Store | Runs where | Tables or keys | Written by |
|---|---|---|---|
| Hotel app | one process, port 5080 | nothing of its own | - |
| db: hotel database | Docker, port 5432 | reservations, saga_runs, idempotency_keys | the API and the saga |
| | | outbox | the saga writes the note; the relay marks it sent |
| | | emails | the email service |
| | | clashes | the API, when two edits of a special request clash |
| | | rooms | db/init.sql; the front desk sets in_service by hand |
| replica | Docker, port 5433 | a copy of db | PostgreSQL itself |
| payments: the card company | Docker, port 5434 | accounts, charges | the card company, when the saga asks |
| cache | Docker, port 6379 | copies of search answers, and the version that retires them | the API: answers on a miss, the version on every booking and cancel |
| broker | Docker, port 6380 | the stream notes | the relay |

One booking (Maya, R7, 12-14 November, R101) left: R101 Confirmed; saga_runs R101 done, Booked, c-R101, 240.00; outbox 9001 sent; emails 9001; charges c-R101 charge 240.00 and Maya at 260.00; one entry in the stream notes with note 9001.

Four parts of one program write to the hotel database: the API, the saga, the relay and the email service.

## One change, three ways

Marketing rewrites the confirmation email (about 4 times a month):

| What happens | Monolith | Modular monolith (today) | Microservices |
|---|---|---|---|
| Which code changes | The email code, and anything else that touches it - nothing stops other code from calling it | Only the Notifications module; the checks prove nothing else uses its insides | Only the notification service |
| What is released | The whole app | The whole app | The notification service alone |
| What restarts | The API, the saga, the relay, the email loop | The same: they are one process | The notification service; bookings keep running |
| Who must agree on the day | Everybody | The booking team and marketing | Marketing alone |
| What a mistake can stop | Anything | Anything that brings the process down | Emails, which can wait (see below) |

The booking team changes the rule for overlapping stays (about once a month):

| What happens | Monolith | Modular monolith (today) | Microservices |
|---|---|---|---|
| Which code changes | The overlap check, and every place that copied it | Reservations (BookingService.hold) and the exclusion constraint in db/init.sql | The booking service and its database |
| What is released | The whole app | The whole app | The booking service |
| What restarts | Everything | Everything: one process | The booking service - which is the part that takes bookings |
| Who must agree on the day | Everybody | The booking team, and marketing because their emails restart too | The booking team alone |
| What a mistake can stop | Anything | Anything | Bookings, in every one of the three ways |

Microservices help only the email change: splitting spares a change only the parts it does not touch, and the overlap rule lives in the very part that takes bookings.

## Who owns what

| Capability | Module | Owner | Data it owns | What it needs from others | How it gets it |
|---|---|---|---|---|---|
| Sell each room once | Rooms, Reservations | booking team | rooms, reservations, saga_runs, idempotency_keys, clashes | the deposit | a call to the card company |
| Take and refund deposits | Payments | booking team | none: the card company owns accounts and charges; saga_runs keeps the charge id | the guest's money | a call |
| Remember that an email is owed | the outbox and its relay | booking team | outbox | - | written in the booking's own transaction |
| Tell the guest | Notifications | marketing team | emails | guest email, room, dates | an event: the note on the broker |

On the wrong side of the line: `emails` is the email service's table, kept in the booking team's database. The draw.io page "Service boundaries" shows the same map.

## What fails with what

- Broker stopped (an event): Nora's booking R102 was answered 201 in 0.04 s. Note 9002 waited unsent in the outbox and was emailed as soon as the broker came back. The email's failure stayed on its side of the line.
- Card company stopped (a call): her second booking, R103, was answered 503 DepositUnconfirmed and Cancelled at once (0.02 s here, because a stopped local server refuses the connection at once; behind Docker's port mapping the course saw about 6 s of trying). The run was left compensating with r-R103 owed; when the app started again it printed "Recovery: R103 was compensating, now compensated.", c-R103 became a void, and Nora paid nothing. Because the booking waits for it, the card company is in the booking's failure domain.

## The whole run

```text
## Step 1 · One booking, and the writes it leaves

  POST docs/requests/maya-r7.json: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}  (0.05 s)
  hotel tables: clashes, emails, idempotency_keys, outbox, reservations, rooms, saga_runs
  payments tables: accounts, charges
  reservations: R101 | Maya | R7 | 2026-11-12 | 2026-11-14 | Confirmed
  saga_runs: R101 | done | Booked | c-R101 | 240.00
  outbox: 9001 | BookingConfirmed | R101 | True
  emails: 9001 | R101
  charges: c-R101 | R101 | charge | 240.00
  Maya's card: 260.00
  broker, XRANGE notes - +: 1796824523672-0 note 9001 event BookingConfirmed reservation R101 payload {"room": "R7", "checkIn": "2026-11-12", "checkOut": "2026-11-14", "guestEmail": "maya@example.com", "reservationId": "R101"}

## Step 4 · An event and a call, each with its far side down

  broker stopped
  POST docs/requests/nora-r8.json: 201 {"id":"R102","status":"Confirmed","notificationFailed":false}  (0.04 s)
  outbox: 9001 | R101 | True; 9002 | R102 | False
  broker started
  outbox: 9001 | R101 | True; 9002 | R102 | True
  emails: 9001 | R101; 9002 | R102
  card company stopped
  POST docs/requests/nora-r7.json: 503 {"title":"DepositUnconfirmed","status":503,"detail":"The card company did not answer, so nothing was booked. Any deposit it took will be refunded."}  (0.02 s)
  saga_runs R103: compensating | DepositUnconfirmed | c-R103 | r-R103
  reservation R103: R103 | Cancelled
  card company started; nothing happens until the app starts again
  app: Recovery: R103 was compensating, now compensated.
  saga_runs R103: compensated | DepositUnconfirmed
  charges R103: c-R103 | void | 0.00
  Nora's card: 260.00
```
