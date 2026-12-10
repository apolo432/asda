-- P16: the reporting service's own database. Only the reporting service writes it.
-- PostgreSQL runs this file once, when the database is first created.

-- The notes already counted. A note handed over again, or read again in a replay, finds its row here.
CREATE TABLE handled_notes (
    note_id    bigint      PRIMARY KEY,
    counted_at timestamptz NOT NULL DEFAULT now()
);

-- The projection: which room is booked for which night. A night counted twice would break the key.
CREATE TABLE nights (
    night          date NOT NULL,
    room           text NOT NULL,
    reservation_id text NOT NULL,
    PRIMARY KEY (night, room)
);
