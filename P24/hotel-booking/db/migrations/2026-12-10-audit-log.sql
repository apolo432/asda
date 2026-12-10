-- Run once on an existing hotel database: psql -U hotel -d hotel -f db/migrations/2026-12-10-audit-log.sql
-- P22, the expand step: the audit record of every change to a booking, and every refused attempt.
-- Append-only. It holds no token and no personal data: the reservation id points to the booking.
CREATE TABLE IF NOT EXISTS audit_log (
    id             bigserial   PRIMARY KEY,
    at             timestamptz NOT NULL DEFAULT now(),
    action         text        NOT NULL CHECK (action IN ('cancel', 'special-request')),
    reservation_id text        NOT NULL,
    key_id         text,                    -- k1, k2 ...: the key that signed the accepted token; NULL if none
    tokenless      boolean     NOT NULL,    -- no Reservation-Token at all: an old client
    status         int         NOT NULL,    -- what the API answered
    token_mode     text        NOT NULL     -- optional or required, as the instance ran
);
CREATE INDEX IF NOT EXISTS audit_log_at ON audit_log (at);
