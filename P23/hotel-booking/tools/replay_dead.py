# tools/replay_dead.py
"""P15: the recovery rule for dead letters - fix the cause first, then replay.

  python tools/replay_dead.py              list notes.dead
  python tools/replay_dead.py --replay     publish every dead letter to notes again, then remove it

Replay is safe because the email service deduplicates by note id: a dead letter whose email was in fact
sent is skipped ("already handled"). A dead letter whose cause was not fixed fails again and comes back to
notes.dead after the same bounded attempts - it is never retried forever. An entry that is not a note at
all (no note id) is listed, never replayed: a person removes it with XDEL after reading it.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from redis import Redis  # noqa: E402

from hotel_booking.notifications.broker import DEAD_LETTERS, STREAM  # noqa: E402

NOTE_FIELDS = ("note", "event", "reservation", "payload")


def main() -> None:
    redis = Redis(host="localhost", port=int(os.getenv("HOTEL_BROKER_PORT", "6380")), decode_responses=True)
    dead = redis.xrange(DEAD_LETTERS)
    if not dead:
        print("notes.dead is empty")
    for entry_id, fields in dead:
        note = fields.get("note", "-")
        print(f"{entry_id}  note {note}  attempts {fields.get('attempts')}  reason: {fields.get('reason')}")
        if "--replay" not in sys.argv:
            continue
        if not all(name in fields for name in NOTE_FIELDS):
            print("   not a note: left in notes.dead for a person")
            continue
        replayed = redis.xadd(STREAM, {name: fields[name] for name in NOTE_FIELDS})
        redis.xdel(DEAD_LETTERS, entry_id)
        print(f"   replayed as {replayed}")


if __name__ == "__main__":
    main()
