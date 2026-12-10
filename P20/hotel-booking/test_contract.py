"""P14: the BookingConfirmed note is a contract between the booking team and the notification team.

The booking side's test: the note the outbox writes still matches docs/contracts/booking-confirmed.v1.json.
The notification side's tests: the contract's own example can be read, and a field added later (a
compatible change) does not break the reader. Run them on every release of either program.
"""
import json
import re
import unittest
from datetime import date
from pathlib import Path

from hotel_booking.notifications import Confirmation
from hotel_booking.notifications.outbox import CONFIRMED_EVENT, Note, OutboxNotificationSender

CONTRACT = json.loads((Path(__file__).parent / "docs/contracts/booking-confirmed.v1.json").read_text(encoding="utf-8"))


def problems(value, schema: dict, where: str = "note") -> list[str]:
    """The parts of JSON Schema the contract uses: type object/string, required, properties, const,
    pattern and format date. Anything the schema does not mention is allowed: that is what lets a
    field be added without a new version."""
    found = []
    if "const" in schema and value != schema["const"]:
        found.append(f"{where} must be {schema['const']!r}")
    if schema.get("type") == "object":
        if not isinstance(value, dict):
            return found + [f"{where} must be an object"]
        found += [f"{where}.{name} is missing" for name in schema.get("required", []) if name not in value]
        for name, inner in schema.get("properties", {}).items():
            if name in value:
                found += problems(value[name], inner, f"{where}.{name}")
    if schema.get("type") == "string":
        if not isinstance(value, str):
            return found + [f"{where} must be text"]
        if "pattern" in schema and not re.search(schema["pattern"], value):
            found.append(f"{where} does not match {schema['pattern']}")
        if schema.get("format") == "date":
            try:
                date.fromisoformat(value)
            except ValueError:
                found.append(f"{where} is not a date")
    return found


class RecordingSession:
    """Stands in for the booking's session: keeps the INSERT's parameters instead of running it."""

    def __init__(self) -> None:
        self.inserted: list[dict] = []

    def execute(self, statement, parameters) -> None:
        self.inserted.append(parameters)


def as_stream_entry(note: Note) -> dict:
    """The entry the relay publishes for a note (RedisStreamBroker.publish), with its payload parsed."""
    return {"note": str(note.id), "event": note.event, "reservation": note.reservation_id,
            "payload": json.loads(note.payload)}


class BookingSideTests(unittest.TestCase):
    def test_the_note_the_outbox_writes_matches_the_contract(self) -> None:
        session = RecordingSession()
        OutboxNotificationSender(session).send_confirmation(
            Confirmation("R101", "maya@example.com", "R7", date(2026, 11, 12), date(2026, 11, 14), "Standard"))

        row = session.inserted[0]
        entry = as_stream_entry(Note(9001, row["event"], row["id"], row["payload"]))

        self.assertEqual([], problems(entry, CONTRACT))
        self.assertEqual(CONFIRMED_EVENT, entry["event"])


class NotificationSideTests(unittest.TestCase):
    def test_the_contract_example_is_valid_and_can_be_read(self) -> None:
        example = CONTRACT["examples"][0]
        self.assertEqual([], problems(example, CONTRACT))

        note = Note(int(example["note"]), example["event"], example["reservation"], json.dumps(example["payload"]))
        self.assertEqual(Confirmation("R101", "maya@example.com", "R7", date(2026, 11, 12), date(2026, 11, 14),
                                      "Standard"), note.confirmation())

    def test_a_field_added_later_does_not_break_the_reader(self) -> None:
        payload = dict(CONTRACT["examples"][0]["payload"], language="uz")  # a compatible change
        self.assertEqual("maya@example.com", Note(9001, CONFIRMED_EVENT, "R101", json.dumps(payload)).confirmation().guest_email)

    def test_a_renamed_field_breaks_the_contract(self) -> None:
        entry = json.loads(json.dumps(CONTRACT["examples"][0]))
        entry["payload"]["email"] = entry["payload"].pop("guestEmail")  # an incompatible change
        self.assertEqual(["note.payload.guestEmail is missing"], problems(entry, CONTRACT))



class VersionTests(unittest.TestCase):
    """P19: contract 1.1 adds the optional roomType. Old and new notes must both stay readable."""

    def test_the_new_producer_writes_roomType(self) -> None:
        session = RecordingSession()
        OutboxNotificationSender(session).send_confirmation(
            Confirmation("R101", "maya@example.com", "R7", date(2026, 11, 12), date(2026, 11, 14), "Standard"))
        self.assertEqual("Standard", json.loads(session.inserted[0]["payload"])["roomType"])

    def test_a_note_written_before_1_1_is_still_valid_and_readable(self) -> None:
        old = CONTRACT["examples"][1]
        self.assertNotIn("roomType", old["payload"])
        self.assertEqual([], problems(old, CONTRACT))
        note = Note(int(old["note"]), old["event"], old["reservation"], json.dumps(old["payload"]))
        self.assertIsNone(note.confirmation().room_type)

    def test_a_reader_from_before_1_1_ignores_roomType(self) -> None:
        # What the 1.0 reader did with a payload: take its five fields by name. roomType is not one of them.
        payload = CONTRACT["examples"][0]["payload"]
        five = {name: payload[name] for name in ("reservationId", "guestEmail", "room", "checkIn", "checkOut")}
        self.assertEqual("maya@example.com", five["guestEmail"])
        self.assertEqual([], problems({**CONTRACT["examples"][0], "payload": five}, CONTRACT))


if __name__ == "__main__":
    unittest.main()
