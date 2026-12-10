# The outbox transaction, statement by statement

> P17 on the course site is a short brief: "model reserve, bill and notify states with compensation; write the booking change and its outbox record in one local transaction and trace the relay's crash windows; replay through an idempotent consumer and explain the bounded exactly-once-effect claim". The hotel app has had the saga and the outbox since P12c; P17 traces them window by window. Executed (Linux, Python 3.13, PostgreSQL 16, Redis 7).

The confirm step (api_saga.py `_confirm`), one transaction in the hotel database:

```sql
BEGIN;
-- compare-and-set: only the driver that still sees 'charged' may confirm
UPDATE saga_runs SET state = 'done', outcome = 'Booked', updated_at = now()
 WHERE reservation_id = 'R101' AND state = 'charged';
-- the reservation itself
UPDATE reservations SET status = 'Confirmed' WHERE id = 'R101';
-- the note: somebody must be told (OutboxNotificationSender)
INSERT INTO outbox (event, reservation_id, payload)
VALUES ('BookingConfirmed', 'R101', '{"reservationId": "R101", "guestEmail": "maya@example.com", ...}');
COMMIT;
```

Either all three are there or none is. There is no moment in which R101 is Confirmed and no email is owed.

The relay, one transaction per note:

```sql
BEGIN;
SELECT id, event, reservation_id, payload::text FROM outbox WHERE NOT sent ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED;
-- XADD notes ... (outside the database: the broker)
UPDATE outbox SET sent = true WHERE id = 9001;
COMMIT;
```

Publish first, mark second: a crash between them (window W4) publishes the note again - never loses it.

The email service, one transaction per entry:

```sql
BEGIN;
INSERT INTO emails (note_id, reservation_id) VALUES (9001, 'R101') ON CONFLICT (note_id) DO NOTHING RETURNING note_id;
-- a row came back: send the email (outside the database: the mail server)
COMMIT;
-- XACK notes email <entry> (outside the database: the broker)
```

The record and the email are in one transaction only as far as the database can promise: the email itself is an outside effect. That is window W5.
