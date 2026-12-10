# Data product: hotel occupancy by night

> Interpretation of the P20 brief: the reporting service's projection (P16, P19), offered to other teams as a data product with a contract.

## Contract

| Item | Promise |
|---|---|
| Owner | reporting team |
| Where | GET http://localhost:5081/occupancy?start=2026-11-01&end=2026-12-01 (the read side, P19) |
| Grain | one row per room and night that is booked: night, room, roomType, reservation |
| Fields | night (date), room (text), roomType (Standard, Deluxe, or null for bookings made before contract 1.1), reservation (R + digits) |
| Freshness | behind the bookings by the relay and the consumer: about 0.3 s normally (docs/cqrs-read-model.md); every answer carries lastNote, the newest note counted |
| Completeness | every confirmed booking whose note was published. Cancellations are not removed yet (no BookingCancelled event) - a known gap |
| Quality checks | a night appears once per room (primary key); a note is counted once (handled_notes) |
| Changes | adding a field is compatible; removing or renaming one is a new version, announced to every consumer, the old one kept for 3 months |

## Retention

| Data | Kept | Then |
|---|---|---|
| nights (the projection) | as long as useful; it is rebuilt from the log | - |
| notes in the broker (the log) | 13 months: enough to rebuild a year of reporting and compare with last year | trimmed with XTRIM MINID; a rebuild can only go back that far |
| stay_events | 7 years (the hotel's accounting rule, an assumption) | archived, then deleted |
| emails (handled note ids) | 30 days: deduplication needs only the redelivery window | deleted |

## Privacy

- The data product holds no personal data: no names, no email addresses - only room, night, type and reservation id. That was a choice: the notes carry guestEmail, and the projection drops it.
- The reservation id links back to a guest only inside the booking context, which owns the personal data and answers a request to erase it.
- The notes in the log do carry guestEmail. Erasure there: the 13-month retention bounds how long; within it, an erased guest's notes are excluded from rebuilds by a deny-list of reservation ids kept by the booking context. Crypto-shredding (encrypting guestEmail with a per-guest key and deleting the key) would be cleaner; not built.
- stay_events carry the guest's name in BookingConfirmed. A request to erase must be weighed against the 7-year rule; the default is to keep the stay and replace the name with "erased" through an upcaster that reads an erasure list - the stored events stay append-only.
