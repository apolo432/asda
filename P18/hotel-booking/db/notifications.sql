-- P14: the notification service's own database. Only the notification service writes it.
-- PostgreSQL runs this file once, when the database is first created.

-- The notes the service has acted on: its inbox. A note handed over a second time finds its row here
-- and sends nothing. The same table as P12c's emails, moved out of the hotel database.
CREATE TABLE emails (
    note_id        bigint      PRIMARY KEY,
    reservation_id text        NOT NULL,
    sent_at        timestamptz NOT NULL DEFAULT now()
);
