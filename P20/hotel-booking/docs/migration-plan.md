# Migration plan: Notifications out of the booking app

> P14 on the course site is a short brief: "plan an incremental extraction with a clear contract and recovery path; produce a service contract, a failure sequence and a migration plan". The steps below are my interpretation of that brief on the hotel project, continuing ADR-009 from P13.

Strangler steps: every step can be released alone, and every step after 2 has a way back.

| Step | What changes | Check before going on | Way back |
|---|---|---|---|
| 1. Contract | `docs/contracts/booking-confirmed.v1.json` and `test_contract.py` in both teams' release checks | 49 tests green; the producer test passes on the booking side | nothing to undo |
| 2. Its own database | `notify-db` in docker-compose.yml, `db/notifications.sql` | `docker compose exec notify-db psql -U notify -d notifications -c "\dt"` lists emails | remove the service |
| 3. The program | `notification_service.py` exists but is not started; the app has the gate `HOTEL_EMAILS_IN_APP`, default 1 | the app behaves exactly as P13 with the gate at 1 | nothing to undo |
| 4. Cutover | stop the app; `python tools/move_emails.py --to-service`; start the app with `HOTEL_EMAILS_IN_APP=0`; start `python notification_service.py` | book once: the service prints "Email for ... sent"; its emails table has the note; the app's has not | step 6 |
| 5. Watch | a week of email releases with the service | every note in the outbox has a row in the service's emails; `XPENDING notes email` stays 0 when idle | step 6 |
| 6. Rollback (if needed) | stop the service; stop the app; `python tools/move_emails.py --back`; start the app with the gate at 1 | book once: the app prints "Email for ... sent"; no earlier note is emailed again | do step 4 again |
| 7. Clean up | after step 5 passes: drop `emails` from the hotel database, remove the in-app email loop and the gate | 0 writes by the booking app to anything of the marketing team's | restore from the last release |

Rules during the move:

- Only one reader of the group `email` at a time. Two readers would split the notes between them and each would deduplicate against a different table.
- The relay and the outbox never move: they must commit with the reservation (ADR-009).
- Copy the email record with both readers stopped, so no email is sent while it is being copied.

Rehearsed end to end in `docs/extraction-trace.md`.
