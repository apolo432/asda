# The booking as a saga

From one run of `python tools/saga_experiment.py` (Linux, Python 3.13, PostgreSQL 16, Redis 7, all servers on one machine). The full output of Steps 3 and 4 is at the end.

## Step 3: hold, charge, confirm

| Booking | What happened | saga_runs | Card company |
|---|---|---|---|
| R101, Maya, R7 | 201 | done, Booked | c-R101 charge 240.00 |
| R102, Ali, R7 | 402: 100 on his card | compensated, DepositDeclined | c-R102 declined 0.00 |

Ali's reservation is Cancelled, written in the same transaction as the decision - the room did not wait.

## Step 4: a later step refused

- Nora booked R8, 20-22 November, with HOTEL_CRASH_AFTER_CHARGE=1. The card company took 240 under c-R103 and the app died: no answer to Nora, the run at room_reserved, R103 Pending.
- While the app was down, R103 held R8: an overlapping booking typed in psql was refused by reservations_no_overlap.
- R8 out of service, Nora's card closed, app started: "Recovery: R103 was room_reserved, now stuck." The charge was asked again under c-R103 and answered from the card company's record - still one charge. R103 was Cancelled; the refund r-R103 was refused because the card is closed.
- The in-tray lists R103 with the note "refund r-R103 refused: the card is closed". Nora is owed 240, and a person has to pay it some other way.
- The same crash with Maya's open card (R104): "Recovery: R104 was room_reserved, now compensated." The refund r-R104 went through; Maya has 260.00 again.

```text
## Step 3 · The booking as a saga

  POST docs/requests/maya-r7.json: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}
  POST docs/requests/ali-r7.json: 402 {"title":"DepositDeclined","status":402,"detail":"The card company declined the deposit for this stay. Nothing was taken."}
  R101: reservation Confirmed; saga_runs done | Booked | None; card c-R101 charge 240.00
  R102: reservation Cancelled; saga_runs compensated | DepositDeclined | None; card c-R102 declined 0.00


## Step 4 · When a later step is refused

  POST docs/requests/nora-r8.json: no answer (RemoteDisconnected)
  app: HOTEL_CRASH_AFTER_CHARGE: c-R103 is charged and the run still says room_reserved - stopping now.
  R103: reservation Pending; saga_runs room_reserved | None | None; card c-R103 charge 240.00
  an overlapping booking typed in psql while the app is down: conflicting key value violates exclusion constraint "reservations_no_overlap"
  R8 taken out of service; Nora's card closed; the app started again
  app: Recovery: R103 was room_reserved, now stuck.
  R103: reservation Cancelled; saga_runs stuck | RoomWithdrawn | refund r-R103 refused: the card is closed; card c-R103 charge 240.00; Nora 260.00
  POST docs/requests/maya-r8.json: no answer (RemoteDisconnected)
  app: HOTEL_CRASH_AFTER_CHARGE: c-R104 is charged and the run still says room_reserved - stopping now.
  the same crash with Maya's open card (R104), R8 out of service again; the app started again
  app: Recovery: R104 was room_reserved, now compensated.
  R104: saga_runs compensated | RoomWithdrawn | None; card c-R104 charge 240.00, r-R104 refund 240.00; Maya 260.00

  the in-tray: SELECT ... FROM saga_runs WHERE state NOT IN ('done', 'compensated')
    R103 | stuck | RoomWithdrawn | refund r-R103 refused: the card is closed

```
