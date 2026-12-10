# Two databases, one booking

All results below come from one run of `python tools/two_phase_experiment.py` (Linux, Python 3.13, PostgreSQL 16; the hotel database, its replica and the payments database are three servers on one machine). The full output is at the end.

## One after the other (Step 2)

Omar books R8 for the night of 24 December: booking R901 and a deposit of 120 EUR.

| Moment | Hotel database | Payments database |
|--------|----------------|-------------------|
| Both pieces of work done | R901 written, not committed | 120 taken from Omar, payment written, not committed |
| The hotel database commits | R901 committed: everybody can see it | still not committed |
| The app dies before the second COMMIT | R901 Confirmed | the transaction is rolled back: no payment, Omar still has 500.00 |

A booking with no payment. Nothing anywhere records that the two belonged together, so nothing will ever finish the second half. The only repair is by hand - `DELETE FROM reservations WHERE id = 'R901'` - and only if somebody notices.

## Promises first (Step 2)

The same booking, R902, with `PREPARE TRANSACTION` instead of `COMMIT`.

| Moment | Hotel database | Payments database |
|--------|----------------|-------------------|
| Both prepared | booking-R902: nobody can see it | payment-R902: Omar still shows 500.00 |
| Both sessions closed | still prepared | still prepared |
| Decision written | decisions: R902 commit | - |
| COMMIT PREPARED on both | R902 Confirmed | 120.00 taken, Omar has 380.00 |

The promises outlived the sessions that made them. Whoever comes back - a person, or a restarted coordinator - can finish the job, because each side still holds its half.

## Bookings through the app (Step 3)

| Request | Answer | What both databases hold afterwards |
|---------|--------|-------------------------------------|
| Maya, R8, 12-14 Nov | 201 R101 | R101 Confirmed; payment R101 240.00; Maya 260.00 |
| Ali, R7, 25-27 Nov (100 EUR in his account) | 402 DepositDeclined | nothing booked, nothing taken; Ali 100.00 |
| Nora, R7, 20-22 Nov, payments database stopped | 503 NotBooked in 7 ms | nothing booked, nothing taken |
| Nora again, payments database back | 201 R104 | R104 Confirmed; payment R104 240.00; Nora 260.00 |

No prepared transaction was left on either database.

## The coordinator dies between the phases (Step 5)

Maya books R7 for 12-14 November (R105, 240 EUR) with HOTEL_CRASH_BETWEEN_PHASES=1. The app writes the decision and stops before telling either database; curl gets no answer.

- Left behind: booking-R105 on the hotel database, payment-R105 on payments, and decisions: R105 commit. Maya's balance still shows 260.00.
- Omar books R7 for 13-15 November and waits. `pg_stat_activity` shows his INSERT as `Lock | transactionid`, blocked by `{0}`: not by a process - by a promise.
- The locks no session holds (pid empty): on the hotel database `reservations`, its primary key, the `reservations_no_overlap` constraint, the `reservation_ids` sequence and the transaction itself; on payments `accounts`, its primary key, `payments` and the transaction.
- The decisions table says commit, so both were finished with `COMMIT PREPARED`. Omar's request answered 409 straight after (it had waited 2 s). Maya has R7 and 20.00 left; Omar's 240 was never taken.

If the table had had no row for R105, nobody could have been told to commit, and `ROLLBACK PREPARED` on both would have been the right finish - Omar would then have got the room.

## The whole run

```text
## Step 2, Part A · One after the other, and the app dies between the commits

  both pieces of work done, nothing committed
  hotel database: COMMIT
  the app dies before the payments COMMIT
  Omar now: bookings: R901 R8 24-25 Dec; payments: none; balance 500.00
  repaired by hand: DELETE FROM reservations WHERE id = 'R901'

## Step 2, Part B · Promises first, and the same crash

  both prepared. Omar now: bookings: none; payments: none; balance 500.00
  both sessions closed. Still prepared: hotel: booking-R902; payments: payment-R902
  decision written: decisions R902 commit
  COMMIT PREPARED on both
  Omar now: bookings: R902 R8 24-25 Dec; payments: R902 120.00; balance 380.00

## Step 3 · Bookings through the app

  POST docs/requests/maya-r8.json: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}  (43 ms)
  Maya: bookings: R101 R8 12-14 Nov; payments: R101 240.00; balance 260.00
  POST docs/requests/ali-r7.json: 402 {"title":"DepositDeclined","status":402,"detail":"The deposit for this stay could not be taken."}  (6 ms)
  Ali:  bookings: none; payments: none; balance 100.00
  payments database stopped
  POST docs/requests/nora-r7.json: 503 {"title":"NotBooked","status":503,"detail":"The payments database did not answer, so nothing was booked."}  (7 ms)
  payments database started
  POST docs/requests/nora-r7.json: 201 {"id":"R104","status":"Confirmed","notificationFailed":false}  (22 ms)
  Nora: bookings: R104 R7 20-22 Nov; payments: R104 240.00; balance 260.00
  prepared transactions left: hotel: none; payments: none

## Step 5 · The coordinator dies between the phases

  POST docs/requests/maya-r7.json: no answer (RemoteDisconnected: Remote end closed connection without response)  (39 ms)
  the app's last line: HOTEL_CRASH_BETWEEN_PHASES: booking-R105 and payment-R105 are prepared and the decision is written; stopping before either database is told.
  decisions: R101 commit, R104 commit, R105 commit, R902 commit
  left behind: hotel: booking-R105; payments: payment-R105
  Maya: bookings: R101 R8 12-14 Nov; payments: R101 240.00; balance 260.00
  Omar's request waits: Lock | transactionid, blocked by [0]: INSERT INTO reservations (id, guest_name...
  locks no session holds (hotel): reservation_ids, reservations, reservations_no_overlap, reservations_pkey, transactionid
  locks no session holds (payments): accounts, accounts_pkey, payments, transactionid
  decisions says R105 commit, so finish both - never the other way round:
    COMMIT PREPARED 'booking-R105'; COMMIT PREPARED 'payment-R105'
  POST docs/requests/omar-r7.json: 409 {"title":"Unavailable","status":409,"detail":"The room is booked for at least one night of this stay."}  (2029 ms)
  Maya: bookings: R101 R8 12-14 Nov, R105 R7 12-14 Nov; payments: R101 240.00, R105 240.00; balance 20.00
  Omar: bookings: R902 R8 24-25 Dec; payments: R902 120.00; balance 380.00
  prepared transactions left: hotel: none; payments: none
```
