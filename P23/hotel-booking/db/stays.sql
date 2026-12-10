-- P20: the front desk's event store. Appended to, never updated: a stay's state is rebuilt from it.
CREATE TABLE stay_events (
    stream      text        NOT NULL,                 -- stay-R101: one stream per reservation
    version     int         NOT NULL CHECK (version >= 1),
    type        text        NOT NULL,                 -- BookingConfirmed, GuestCheckedIn, RoomChanged, GuestCheckedOut
    schema      int         NOT NULL DEFAULT 1,       -- the shape of this event type; the upcaster reads old shapes
    data        jsonb       NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (stream, version)                     -- two appends decided from the same version: one is refused
);

-- The state at one version, so a long stream is not replayed from 1 on every read. Can be dropped at any
-- time: it is rebuilt from the events.
CREATE TABLE stay_snapshots (
    stream  text  PRIMARY KEY,
    version int   NOT NULL,
    state   jsonb NOT NULL
);
