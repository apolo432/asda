"""P20: one stay, rebuilt from its events, and the front desk's commands on it."""
from __future__ import annotations

from hotel_booking.stays.event_store import ConcurrencyConflict, Event, EventStore

EMPTY = {"status": "Expected", "room": None, "roomType": None, "guest": None}


def apply(state: dict, event: Event) -> dict:
    """The only place that knows what an event means. Applying the same events always gives the same state."""
    if event.type == "BookingConfirmed":
        return {**state, "status": "Expected", "room": event.data["room"], "roomType": event.data.get("roomType"),
                "guest": event.data["guestName"]}
    if event.type == "GuestCheckedIn":
        return {**state, "status": "InHouse", "desk": event.data["desk"]}
    if event.type == "RoomChanged":
        return {**state, "room": event.data["to"], "roomType": event.data.get("toType")}
    if event.type == "GuestCheckedOut":
        return {**state, "status": "Departed"}
    return state  # an event type this version does not know: ignored, never an error


def load(store: EventStore, stream: str) -> tuple[int, dict]:
    """The stay's state and version: from the snapshot, if there is one, then the events after it."""
    version, state = store.snapshot(stream) or (0, dict(EMPTY))
    for event in store.read(stream, after_version=version):
        state, version = apply(state, event), event.version
    return version, state


def load_at(store: EventStore, stream: str, version: int) -> dict:
    """The state as it was at one version: what a desk saw when it read the stay then."""
    state = dict(EMPTY)
    for event in store.read(stream):
        if event.version <= version:
            state = apply(state, event)
    return state


class RuleBroken(Exception):
    pass


def check_in(store: EventStore, stream: str, desk: str, decided_at: int | None = None) -> int:
    """Checks the guest in. decided_at is the version the desk read the stay at: the rule is checked on
    what the desk saw, and the append says so - if the stream has moved on, the store refuses it."""
    if decided_at is None:
        decided_at, state = load(store, stream)
    else:
        state = load_at(store, stream, decided_at)
    if state["status"] != "Expected":
        raise RuleBroken(f"{stream} is {state['status']}: only an expected guest can check in")
    return store.append(stream, decided_at, [("GuestCheckedIn", {"desk": desk}, 1)])


def check_out(store: EventStore, stream: str, desk: str) -> int:
    version, state = load(store, stream)
    if state["status"] != "InHouse":
        raise RuleBroken(f"{stream} is {state['status']}: only a guest in the house can check out")
    return store.append(stream, version, [("GuestCheckedOut", {"desk": desk}, 1)])


__all__ = ["ConcurrencyConflict", "RuleBroken", "apply", "check_in", "check_out", "load", "load_at"]
