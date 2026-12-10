# ADR-010: extract Notifications step by step, behind a gate, with a way back

## Status

Accepted, 9 December 2026 (P14). Carries out ADR-009. Interpretation of the P14 brief, see docs/migration-plan.md.

## Context

ADR-009 decided that Notifications becomes its own program with its own database. Moving it in one release would change three things at once - the program, its database and where emails are recorded - with no way to tell which broke, and no quick way back.

## Decision

- The note on the broker is a written contract, `BookingConfirmed` v1, checked by `test_contract.py` on both sides.
- The notification service is `notification_service.py`: it reads the group `email` and records note ids in its own database (`notify-db`, `db/notifications.sql`). It reads no table of the booking team's.
- The booking app gets a gate, `HOTEL_EMAILS_IN_APP`: 1 (default) sends emails in the app as before, 0 leaves them to the service. The relay and the outbox stay in the app.
- Moving between the two copies the record of sent emails first (`tools/move_emails.py`), with both readers stopped.

## Consequences

- Rehearsed: 5 notes, 5 emails across a cutover, a stopped service, a service release and a rollback; none twice (docs/extraction-trace.md).
- The booking API was not restarted for the service's release and answered throughout.
- Worse: during the move there are two places an email can be recorded, and a person has to run the copy at the right moment. A mistake (two readers at once, or a skipped copy) can send an email twice; it can never lose one, because the note stays in the broker until acknowledged.
- The gate and the in-app email loop are temporary code, removed in step 7 of the plan.

## Rejected

- Moving everything in one release: no way back short of restoring the old release, and three changes to tell apart.
- Letting the service read the hotel database's `emails` table to avoid the copy: the shared table ADR-009 removes.
- Running both readers for a while: they split the notes and deduplicate against different tables.

## What would change our mind

- If the copy step goes wrong in practice, keep the service's record as the only one from the start and make the app's loop (the way back) use the service's database through its own API.
