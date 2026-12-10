"""P20: the front desk's event store - expected versions, snapshots, an upcaster and a rebuild."""
import json
import unittest
from pathlib import Path

from hotel_booking.stays.event_store import ConcurrencyConflict, InMemoryEventStore
from hotel_booking.stays.stay import RuleBroken, check_in, check_out, load, load_at

SUPPLIED = [json.loads(line) for line in (Path(__file__).parent / "docs/events/stays-supplied.jsonl").read_text().splitlines()]


def supplied_store() -> InMemoryEventStore:
    store = InMemoryEventStore()
    for event in SUPPLIED:
        version = len(store.read(event["stream"]))
        store.append(event["stream"], version, [(event["type"], event["data"], event["schema"])])
    return store


def in_house(store: InMemoryEventStore) -> list[str]:
    """A projection rebuilt from every event: which stays are in the house now."""
    streams = sorted({event.stream for event in store.all_events()})
    return [stream for stream in streams if load(store, stream)[1]["status"] == "InHouse"]


class StayTests(unittest.TestCase):
    def test_a_stay_is_rebuilt_from_its_events(self) -> None:
        version, state = load(supplied_store(), "stay-R101")
        self.assertEqual(4, version)
        self.assertEqual({"status": "Departed", "room": "R7", "roomType": "Standard", "guest": "Omar", "desk": "desk-1"},
                         state)

    def test_a_snapshot_gives_the_same_state_with_fewer_events_read(self) -> None:
        store = supplied_store()
        full = load(store, "stay-R101")
        store.save_snapshot("stay-R101", 2, load_at(store, "stay-R101", 2))
        self.assertEqual(full, load(store, "stay-R101"))
        self.assertEqual(2, len(store.read("stay-R101", after_version=2)), "only the events after the snapshot")

    def test_two_desks_deciding_from_the_same_version_cannot_both_win(self) -> None:
        store = supplied_store()
        check_in(store, "stay-R103", "desk-1", decided_at=1)
        with self.assertRaises(ConcurrencyConflict):
            check_in(store, "stay-R103", "desk-2", decided_at=1)
        self.assertEqual(2, load(store, "stay-R103")[0], "one GuestCheckedIn, not two")

    def test_deciding_again_from_the_new_version_applies_the_rule(self) -> None:
        store = supplied_store()
        check_in(store, "stay-R103", "desk-1")
        with self.assertRaises(RuleBroken):
            check_in(store, "stay-R103", "desk-2")

    def test_check_out_needs_a_guest_in_the_house(self) -> None:
        with self.assertRaises(RuleBroken):
            check_out(supplied_store(), "stay-R103", "desk-1")

    def test_the_upcaster_fills_the_room_type_of_an_old_event(self) -> None:
        store = supplied_store()
        first = store.read("stay-R101")[0]
        self.assertEqual((2, "Deluxe"), (first.schema, first.data["roomType"]), "R8 is Deluxe; stored as schema 1")

    def test_a_projection_rebuilt_from_all_events(self) -> None:
        self.assertEqual(["stay-R102"], in_house(supplied_store()))

    def test_an_event_type_this_version_does_not_know_is_ignored(self) -> None:
        store = supplied_store()
        store.append("stay-R102", 2, [("MinibarUsed", {"item": "water"}, 1)])
        self.assertEqual("InHouse", load(store, "stay-R102")[1]["status"])


if __name__ == "__main__":
    unittest.main()
