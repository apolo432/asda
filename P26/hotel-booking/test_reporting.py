"""P16: the nights projection - counted once, however many times the log is read."""
import json
import unittest
from datetime import date

from hotel_booking.notifications.outbox import CONFIRMED_EVENT, Note
from hotel_booking.reporting.projection import nights_of, project


class DictNights:
    def __init__(self) -> None:
        self.handled: set[int] = set()
        self.nights: dict[tuple[date, str], str] = {}

    def first_time(self, note_id: int) -> bool:
        if note_id in self.handled:
            return False
        self.handled.add(note_id)
        return True

    def book_nights(self, reservation_id: str, room: str, nights: list[date], room_type: str | None) -> None:
        for night in nights:
            self.nights[(night, room)] = (reservation_id, room_type)


def note(note_id: int, reservation: str, room: str, check_in: str, check_out: str) -> Note:
    return Note(note_id, CONFIRMED_EVENT, reservation, json.dumps(
        {"reservationId": reservation, "guestEmail": "maya@example.com", "room": room,
         "checkIn": check_in, "checkOut": check_out}))


class ProjectionTests(unittest.TestCase):
    def test_a_stay_is_counted_night_by_night(self) -> None:
        self.assertEqual([date(2026, 11, 12), date(2026, 11, 13)], nights_of(date(2026, 11, 12), date(2026, 11, 14)))

    def test_a_replay_of_the_whole_log_changes_nothing(self) -> None:
        store = DictNights()
        log = [note(9001, "R101", "R7", "2026-11-12", "2026-11-14"), note(9002, "R102", "R8", "2026-11-20", "2026-11-22")]
        first = [project(entry, store) for entry in log]
        snapshot = dict(store.nights)

        replay = [project(entry, store) for entry in log]

        self.assertEqual([2, 2], first)
        self.assertEqual([0, 0], replay)
        self.assertEqual(snapshot, store.nights)

    def test_old_and_new_notes_are_both_counted(self) -> None:
        store = DictNights()
        old = note(8001, "R100", "R8", "2026-11-01", "2026-11-02")
        new = Note(9001, CONFIRMED_EVENT, "R101", json.dumps(
            {"reservationId": "R101", "guestEmail": "maya@example.com", "room": "R7", "roomType": "Standard",
             "checkIn": "2026-11-12", "checkOut": "2026-11-13"}))
        project(old, store)
        project(new, store)
        self.assertEqual(("R100", None), store.nights[(date(2026, 11, 1), "R8")], "1.0 note: no type")
        self.assertEqual(("R101", "Standard"), store.nights[(date(2026, 11, 12), "R7")])

    def test_another_kind_of_note_is_ignored(self) -> None:
        store = DictNights()
        self.assertEqual(0, project(Note(9003, "SomethingElse", "R103", "{}"), store))
        self.assertEqual(set(), store.handled)


if __name__ == "__main__":
    unittest.main()
