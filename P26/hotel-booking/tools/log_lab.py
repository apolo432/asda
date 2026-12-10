# tools/log_lab.py
"""P16 lab: a two-partition log with keys, offsets and two consumer groups - Kafka's model, simulated on
two Redis streams (lab.p0 and lab.p1) of the broker. It touches nothing of the app's own stream.

    python tools/log_lab.py

What a real Kafka adds that this does not: partitions spread over several brokers, replication, and
retention by time or size enforced by the broker. The rules shown here are the same: a key always goes
to the same partition, order holds only inside one partition, and every group has its own offsets.
"""
from __future__ import annotations

import os
import zlib

from redis import Redis

PARTITIONS = ("lab.p0", "lab.p1")
EVENTS = [("R101", "BookingConfirmed"), ("R104", "BookingConfirmed"), ("R101", "SpecialRequestChanged"),
          ("R105", "BookingConfirmed"), ("R104", "BookingCancelled"), ("R101", "BookingCancelled")]


def partition_of(key: str) -> str:
    """The same key, the same partition, always: crc32 of the key, modulo the number of partitions."""
    return PARTITIONS[zlib.crc32(key.encode()) % len(PARTITIONS)]


def offsets(redis: Redis, group: str) -> str:
    parts = []
    for stream in PARTITIONS:
        info = next(g for g in redis.xinfo_groups(stream) if g["name"] == group)
        parts.append(f"{stream}: read up to {info['last-delivered-id']}, lag {info.get('lag')}")
    return "; ".join(parts)


def consume(redis: Redis, group: str, consumer: str, limit: int, seen: set[tuple[str, str]]) -> list[str]:
    """Reads up to limit records from each partition and acknowledges them. The effect is recorded under
    (key, record id), so reading a record again - a replay - has no second effect."""
    done = []
    for stream in PARTITIONS:
        answer = redis.xreadgroup(group, consumer, {stream: ">"}, count=limit)
        for _, entries in answer:
            for entry_id, fields in entries:
                effect = (fields["key"], fields["n"])
                again = effect in seen
                seen.add(effect)
                redis.xack(stream, group, entry_id)
                done.append(f"{stream} {entry_id} #{fields['n']} {fields['key']} {fields['event']}"
                            + (" (seen before: no second effect)" if again else ""))
    return done


def main() -> None:
    redis = Redis(host="localhost", port=int(os.getenv("HOTEL_BROKER_PORT", "6380")), decode_responses=True)
    redis.delete(*PARTITIONS)
    for stream in PARTITIONS:
        for group in ("email", "reporting"):
            redis.xgroup_create(stream, group, id="0", mkstream=True)

    print("## Producing: the key decides the partition\n")
    for number, (key, event) in enumerate(EVENTS, start=1):
        stream = partition_of(key)
        entry = redis.xadd(stream, {"n": str(number), "key": key, "event": event})
        print(f"  #{number} {key} {event:<22} -> {stream} {entry}")
    for stream in PARTITIONS:
        print(f"  {stream}: " + ", ".join(f"#{f['n']} {f['key']} {f['event']}" for _, f in redis.xrange(stream)))

    email_seen: set[tuple[str, str]] = set()
    reporting_seen: set[tuple[str, str]] = set()

    print("\n## The email group reads everything; the reporting group reads one record per partition, then stops\n")
    for line in consume(redis, "email", "email-1", 10, email_seen):
        print(f"  email: {line}")
    for line in consume(redis, "reporting", "reporting-1", 1, reporting_seen):
        print(f"  reporting: {line}")
    print(f"\n  offsets, email:     {offsets(redis, 'email')}")
    print(f"  offsets, reporting: {offsets(redis, 'reporting')}")

    print("\n## The reporting group restarts under a new consumer name and goes on from its own offsets\n")
    for line in consume(redis, "reporting", "reporting-2", 10, reporting_seen):
        print(f"  reporting: {line}")
    print(f"\n  offsets, reporting: {offsets(redis, 'reporting')}")

    first = partition_of("R101")
    print(f"\n## Replay: the reporting group's offset on {first} (where R101 lives) is set back to the start\n")
    redis.xgroup_setid(first, "reporting", id="0")
    for line in consume(redis, "reporting", "reporting-2", 10, reporting_seen):
        print(f"  reporting: {line}")
    print(f"\n  offsets, email:     {offsets(redis, 'email')}   (unchanged by the other group's replay)")
    print(f"  effects: email {len(email_seen)}, reporting {len(reporting_seen)} - one per record, replay included")

    redis.delete(*PARTITIONS)


if __name__ == "__main__":
    main()
