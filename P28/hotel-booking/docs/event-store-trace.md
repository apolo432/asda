# The front desk's event store: replay evidence

> P20 on the course site is a short brief: "use a small supplied event stream, a snapshot and an expected version; reject a conflicting append and rebuild a projection; sketch an upcaster; compare storage choices and document a data-product contract, retention and privacy". Here the supplied stream is the front desk's (`docs/events/stays-supplied.jsonl`), stored on PostgreSQL. Executed (Linux, Python 3.13, PostgreSQL 16).

From one run of `python tools/event_store_lab.py`. Full output at the end.

| What | Result |
|---|---|
| Append with expected versions | 7 events in 3 streams; each append named the version it was decided from |
| Replay | stay-R101 rebuilt at v4: Departed, moved from R8 to R7; stay-R102 InHouse; stay-R103 Expected |
| Snapshot | stay-R101 at v2 saved; a load read only v3 and v4 and gave the same state as the full replay |
| Conflicting append | two desks, both from v1, at the same moment: one appended v2, the other was refused ("expected version 1, the stream is at 2"). Reading again, it decided again and the rule said no: Nora is already InHouse. One GuestCheckedIn in the store |
| Upcaster | stay-R101 v1 is stored as schema 1 without roomType and read as schema 2 with roomType Deluxe; the stored row is never rewritten |
| Rebuilt projection | in the house: stay-R102 in R7, stay-R103 in R8 - from 8 events in 11 ms |

Why the conflict cannot slip through even when both desks check at the same instant: the primary key (stream, version) lets only one row v2 exist. The check before the INSERT gives the clear message; the key is the guarantee.

## The upcaster, sketched for the next change

| Event | Stored shapes | Read as | Rule |
|---|---|---|---|
| BookingConfirmed | schema 1 (no roomType), schema 2 | schema 2 | add roomType from the room number (R7 Standard, R8 Deluxe) - only because a room's type never changes |
| GuestCheckedIn | schema 1 | schema 1 | - |
| (next) GuestCheckedIn schema 2 with `checkedInAt` | - | schema 2 | an upcaster may not invent a time: schema 1 is read with `checkedInAt: null`, and readers must accept that |

An upcaster may add only what it can know for certain; anything else is an optional field.

```text
## The supplied stream, appended event by event with its expected version

  stay-R101 v1: BookingConfirmed (schema 1)
  stay-R101 v2: GuestCheckedIn (schema 1)
  stay-R101 v3: RoomChanged (schema 1)
  stay-R101 v4: GuestCheckedOut (schema 1)
  stay-R102 v1: BookingConfirmed (schema 2)
  stay-R102 v2: GuestCheckedIn (schema 1)
  stay-R103 v1: BookingConfirmed (schema 2)

## Replay: each stay rebuilt from its events

  stay-R101 at v4: {'status': 'Departed', 'room': 'R7', 'roomType': 'Standard', 'guest': 'Omar', 'desk': 'desk-1'}
  stay-R102 at v2: {'status': 'InHouse', 'room': 'R7', 'roomType': 'Standard', 'guest': 'Maya', 'desk': 'desk-1'}
  stay-R103 at v1: {'status': 'Expected', 'room': 'R8', 'roomType': 'Deluxe', 'guest': 'Nora'}

## A snapshot of stay-R101 at v2, then a load

  snapshot: (2, {'desk': 'desk-1', 'room': 'R8', 'guest': 'Omar', 'status': 'InHouse', 'roomType': 'Deluxe'})
  events read after it: ['v3 RoomChanged', 'v4 GuestCheckedOut']
  state: (4, {'desk': 'desk-1', 'room': 'R7', 'guest': 'Omar', 'status': 'Departed', 'roomType': 'Standard'}) - the same as the full replay

## Two desks check Nora in at the same moment, both having read stay-R103 at v1

  desk-1: refused: stay-R103: expected version 1, the stream is at 2
  desk-2: appended, the stream is now at v2
  desk-1 reads again and decides again: stay-R103 is InHouse: only an expected guest can check in
  stay-R103 in the store: [(1, 'BookingConfirmed', None), (2, 'GuestCheckedIn', 'desk-2')]

## The upcaster: stay-R101's first event as stored and as read

  stored: schema 1, {'room': 'R8', 'checkIn': '2026-12-24', 'checkOut': '2026-12-26', 'guestName': 'Omar', 'reservationId': 'R101'}
  read:   schema 2, {'room': 'R8', 'checkIn': '2026-12-24', 'checkOut': '2026-12-26', 'guestName': 'Omar', 'reservationId': 'R101', 'roomType': 'Deluxe'}

## A projection rebuilt from every event: who is in the house

  [('stay-R102', 'R7'), ('stay-R103', 'R8')] (8 events, 11 ms)
```
