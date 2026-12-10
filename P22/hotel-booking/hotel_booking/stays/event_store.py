"""P20: an append-only event store with expected versions, snapshots and a read-time upcaster."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Protocol

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

ROOM_TYPES = {"R7": "Standard", "R8": "Deluxe"}  # what the upcaster may look up; fixed since P03


@dataclass(frozen=True)
class Event:
    stream: str
    version: int            # 1 for the first event of a stream, then 2, 3 ...
    type: str
    data: dict
    schema: int = 1         # the version of this event type's shape, not of the stream
    recorded_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))


class ConcurrencyConflict(Exception):
    """The stream moved on since the caller read it: decide again from the new version."""

    def __init__(self, stream: str, expected: int, actual: int) -> None:
        super().__init__(f"{stream}: expected version {expected}, the stream is at {actual}")
        self.expected, self.actual = expected, actual


def upcast(event: Event) -> Event:
    """Old shapes are turned into the newest when read, never rewritten in the store.

    BookingConfirmed schema 1 (before contract 1.1) has no roomType; schema 2 has. The room's type is
    looked up from the room number, which never changes - an upcaster may only add what it can know."""
    if event.type == "BookingConfirmed" and event.schema == 1:
        return Event(event.stream, event.version, event.type,
                     {**event.data, "roomType": ROOM_TYPES.get(event.data["room"])}, 2, event.recorded_at)
    return event


class EventStore(Protocol):
    def append(self, stream: str, expected_version: int, events: list[tuple[str, dict, int]]) -> int: ...
    def read(self, stream: str, after_version: int = 0) -> list[Event]: ...
    def save_snapshot(self, stream: str, version: int, state: dict) -> None: ...
    def snapshot(self, stream: str) -> tuple[int, dict] | None: ...
    def all_events(self) -> list[Event]: ...


class InMemoryEventStore:
    def __init__(self) -> None:
        self._streams: dict[str, list[Event]] = {}
        self._snapshots: dict[str, tuple[int, dict]] = {}
        self._lock = threading.Lock()

    def append(self, stream: str, expected_version: int, events: list[tuple[str, dict, int]]) -> int:
        with self._lock:
            current = self._streams.setdefault(stream, [])
            if len(current) != expected_version:
                raise ConcurrencyConflict(stream, expected_version, len(current))
            for kind, data, schema in events:
                current.append(Event(stream, len(current) + 1, kind, data, schema))
            return len(current)

    def read(self, stream: str, after_version: int = 0) -> list[Event]:
        return [upcast(event) for event in self._streams.get(stream, []) if event.version > after_version]

    def save_snapshot(self, stream: str, version: int, state: dict) -> None:
        self._snapshots[stream] = (version, dict(state))

    def snapshot(self, stream: str) -> tuple[int, dict] | None:
        return self._snapshots.get(stream)

    def all_events(self) -> list[Event]:
        return [upcast(event) for events in self._streams.values() for event in events]


class PostgresEventStore:
    """stay_events and stay_snapshots (db/stays.sql). The primary key (stream, version) is what refuses the
    second of two appends decided from the same version, even when both checked at the same moment."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def append(self, stream: str, expected_version: int, events: list[tuple[str, dict, int]]) -> int:
        with self._engine.begin() as connection:
            actual = connection.execute(text("SELECT coalesce(max(version), 0) FROM stay_events WHERE stream = :s"),
                                        {"s": stream}).scalar_one()
            if actual != expected_version:
                raise ConcurrencyConflict(stream, expected_version, actual)
            try:
                for offset, (kind, data, schema) in enumerate(events, start=1):
                    connection.execute(text(
                        "INSERT INTO stay_events (stream, version, type, schema, data)"
                        " VALUES (:s, :v, :t, :schema, CAST(:d AS jsonb))"),
                        {"s": stream, "v": expected_version + offset, "t": kind, "schema": schema, "d": json.dumps(data)})
            except IntegrityError:
                # Another append took the same version between our check and our insert.
                raise ConcurrencyConflict(stream, expected_version, expected_version + 1) from None
            return expected_version + len(events)

    def read(self, stream: str, after_version: int = 0) -> list[Event]:
        with self._engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT stream, version, type, data, schema, recorded_at FROM stay_events"
                " WHERE stream = :s AND version > :v ORDER BY version"), {"s": stream, "v": after_version}).all()
        return [upcast(Event(r.stream, r.version, r.type, r.data, r.schema, r.recorded_at.isoformat(timespec="seconds")))
                for r in rows]

    def save_snapshot(self, stream: str, version: int, state: dict) -> None:
        with self._engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO stay_snapshots (stream, version, state) VALUES (:s, :v, CAST(:state AS jsonb))"
                " ON CONFLICT (stream) DO UPDATE SET version = excluded.version, state = excluded.state"),
                {"s": stream, "v": version, "state": json.dumps(state)})

    def snapshot(self, stream: str) -> tuple[int, dict] | None:
        with self._engine.connect() as connection:
            row = connection.execute(text("SELECT version, state FROM stay_snapshots WHERE stream = :s"),
                                     {"s": stream}).first()
        return (row.version, row.state) if row else None

    def all_events(self) -> list[Event]:
        with self._engine.connect() as connection:
            rows = connection.execute(text("SELECT stream, version, type, data, schema, recorded_at FROM stay_events"
                                           " ORDER BY recorded_at, stream, version")).all()
        return [upcast(Event(r.stream, r.version, r.type, r.data, r.schema, r.recorded_at.isoformat(timespec="seconds")))
                for r in rows]


Fold = Callable[[dict, Event], dict]
