"""P12c Step 2: the message broker - Redis Streams, on the broker service in docker-compose.yml.

A stream is a log with acknowledgements. Every note published stays in it; a reader is handed the
notes it has not been handed yet; and a note handed over but never acknowledged is handed back when
the same reader asks again from the start - which is what saves an email whose reader was killed.
P15: a note that keeps failing is handed back at most MAX_ATTEMPTS times, with a growing wait, and then
moved to the stream notes.dead.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from redis import Redis
from redis.exceptions import ResponseError

from hotel_booking.notifications.outbox import Note

STREAM = "notes"
GROUP = "email"     # one group per kind of reader: email, and from P16 reporting
CONSUMER = "hotel"  # a fixed name: after a restart this reader is handed back what it never acknowledged


DEAD_LETTERS = "notes.dead"  # P15: notes that failed MAX_ATTEMPTS times, kept for a person and for replay
MAX_ATTEMPTS = 4               # P15: a note is tried at most this many times before it is dead-lettered
FIRST_RETRY_MS = 500           # P15: the wait before the second attempt; it doubles before each later one


def retry_wait_ms(attempts: int) -> int:
    """How long a note that has failed `attempts` times waits before it is handed over again: 500, 1000,
    2000 ms. A note left pending by a reader that was killed has waited far longer, so it comes back at once."""
    return FIRST_RETRY_MS * 2 ** (attempts - 1)


@dataclass(frozen=True)
class Delivery:
    """One note as the broker handed it over. entry_id is the broker's id for this copy: a note
    published twice is two entries carrying the same note id.

    P15: attempt counts how many times this entry has been handed over, this time included. note is
    None for an entry that is not a readable note (a poison message); fields keep what it carried."""
    entry_id: str
    note: Note | None
    attempt: int = 1
    fields: dict[str, str] = field(default_factory=dict)


def to_delivery(entry_id: str, fields: dict[str, str], attempt: int) -> Delivery:
    try:
        note = Note(int(fields["note"]), fields["event"], fields["reservation"], fields["payload"])
    except (KeyError, ValueError):
        note = None
    return Delivery(entry_id, note, attempt, dict(fields))


class RedisStreamBroker:
    """Publish, read and acknowledge, and nothing else: the only file that knows the broker is Redis."""

    def __init__(self, connect: Callable[[], Redis], group: str = GROUP, consumer: str = CONSUMER) -> None:
        self._connect = connect
        self._redis = connect()
        # P16: each group has its own place in the stream; the same notes are read by every group.
        self.group = group
        self._consumer = consumer

    def ensure_group(self) -> None:
        # From id 0, so notes published before the email service first started are read too.
        # The group already existing is the normal case after the first start.
        try:
            self._redis.xgroup_create(STREAM, self.group, id="0", mkstream=True)
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise

    def publish(self, note: Note) -> None:
        # With appendfsync always, XADD answers only once the note is on the broker's disk.
        self._redis.xadd(STREAM, {"note": str(note.id), "event": note.event, "reservation": note.reservation_id,
                                  "payload": note.payload})

    def read(self) -> list[Delivery]:
        # P15: first this reader's own unacknowledged notes whose wait is over - claimed again, which
        # counts one more attempt - then new ones (">"). No BLOCK: the email service asks again every
        # 200 ms, which every course language can do the same way.
        pending = self._redis.xpending_range(STREAM, self.group, "-", "+", 10, consumername=self._consumer)
        due = {entry["message_id"]: entry["times_delivered"] for entry in pending
               if entry["time_since_delivered"] >= retry_wait_ms(entry["times_delivered"])}
        if due:
            claimed = self._redis.xclaim(STREAM, self.group, self._consumer, 0, list(due))
            deliveries = [to_delivery(entry_id, fields, due[entry_id] + 1)
                          for entry_id, fields in claimed if fields]
            if deliveries:
                return deliveries
        answer = self._redis.xreadgroup(self.group, self._consumer, {STREAM: ">"}, count=10)
        return [to_delivery(entry_id, fields, 1) for _, entries in answer for entry_id, fields in entries if fields]

    def acknowledge(self, delivery: Delivery) -> None:
        self._redis.xack(STREAM, self.group, delivery.entry_id)

    def dead_letter(self, delivery: Delivery, reason: str) -> None:
        """P15: keep the entry, as it came, in notes.dead with why it failed - then acknowledge it, so it
        is never handed over again by itself. Written before the ack: a
        crash in between leaves it in both places, and the replay deduplicates by note id."""
        self._redis.xadd(DEAD_LETTERS, {**delivery.fields, "entry": delivery.entry_id, "group": self.group,
                                        "reason": reason[:200],
                                        "attempts": str(delivery.attempt)})
        self._redis.xack(STREAM, self.group, delivery.entry_id)

    def reconnect(self) -> None:
        """After any error: drop the connection and open a new one, so a broker that was restarted is
        simply connected to afresh."""
        try:
            self._redis.close()
        finally:
            self._redis = self._connect()
