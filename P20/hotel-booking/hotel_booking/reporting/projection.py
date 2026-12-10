"""P16: the nights projection - one row per room and night, built from BookingConfirmed notes.

A note can be handed over twice, and the whole log can be read again on purpose (a replay). The note id
is recorded in the same transaction as the nights it adds, so a second reading adds nothing."""
from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from hotel_booking.notifications.outbox import CONFIRMED_EVENT, Note


class NightsStore(Protocol):
    def first_time(self, note_id: int) -> bool: ...
    def book_nights(self, reservation_id: str, room: str, nights: list[date], room_type: str | None) -> None: ...


def nights_of(check_in: date, check_out: date) -> list[date]:
    """12-14 November is two nights: the 12th and the 13th."""
    return [check_in + timedelta(days=day) for day in range((check_out - check_in).days)]


def project(note: Note, store: NightsStore) -> int:
    """Adds the note's nights to the projection; returns how many were added."""
    if note.event != CONFIRMED_EVENT:
        return 0  # another kind of note: not this projection's business, and not an error
    fields = json.loads(note.payload)
    if not store.first_time(note.id):
        print(f"Reporting: note {note.id} again: already counted.", flush=True)
        return 0
    nights = nights_of(date.fromisoformat(fields["checkIn"]), date.fromisoformat(fields["checkOut"]))
    # P19: roomType is optional in contract 1.1; a note written before it is counted with no type.
    store.book_nights(note.reservation_id, fields["room"], nights, fields.get("roomType"))
    print(f"Reporting: {note.reservation_id} counted, {len(nights)} nights of {fields['room']} (note {note.id}).",
          flush=True)
    return len(nights)


class PostgresNights:
    """The reporting database (db/reporting.sql), on one transaction of the reporting service."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def first_time(self, note_id: int) -> bool:
        row = self._session.execute(text("INSERT INTO handled_notes (note_id) VALUES (:note) "
                                         "ON CONFLICT (note_id) DO NOTHING RETURNING note_id"), {"note": note_id}).first()
        return row is not None

    def book_nights(self, reservation_id: str, room: str, nights: list[date], room_type: str | None) -> None:
        for night in nights:
            self._session.execute(text("INSERT INTO nights (night, room, reservation_id, room_type)"
                                       " VALUES (:night, :room, :id, :type)"),
                                  {"night": night, "room": room, "id": reservation_id, "type": room_type})
