# tools/event_store_lab.py
"""P20: the front desk's event store on PostgreSQL - replay, a snapshot, two desks at once, an upcaster
and a rebuilt projection. Prints the evidence for docs/event-store-trace.md.

Run it from the hotel-booking folder with the databases up (docker compose up -d --wait):
    python tools/event_store_lab.py

It empties stay_events and stay_snapshots first; nothing else is touched.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from sqlalchemy import create_engine, text  # noqa: E402

from hotel_booking.stays.event_store import ConcurrencyConflict, PostgresEventStore  # noqa: E402
from hotel_booking.stays.stay import RuleBroken, check_in, load, load_at  # noqa: E402

ENGINE = create_engine(f"postgresql+psycopg://hotel:hotel@localhost:{os.getenv('HOTEL_DB_PORT', '5432')}/hotel")


def main() -> None:
    store = PostgresEventStore(ENGINE)
    with ENGINE.begin() as connection:
        connection.execute(text("TRUNCATE stay_events, stay_snapshots"))

    print("## The supplied stream, appended event by event with its expected version\n")
    for line in (PROJECT / "docs/events/stays-supplied.jsonl").read_text().splitlines():
        event = json.loads(line)
        version = load(store, event["stream"])[0]
        now = store.append(event["stream"], version, [(event["type"], event["data"], event["schema"])])
        print(f"  {event['stream']} v{now}: {event['type']} (schema {event['schema']})")

    print("\n## Replay: each stay rebuilt from its events\n")
    for stream in ("stay-R101", "stay-R102", "stay-R103"):
        version, state = load(store, stream)
        print(f"  {stream} at v{version}: {state}")

    print("\n## A snapshot of stay-R101 at v2, then a load\n")
    store.save_snapshot("stay-R101", 2, load_at(store, "stay-R101", 2))
    print(f"  snapshot: {store.snapshot('stay-R101')}")
    print(f"  events read after it: {[f'v{e.version} {e.type}' for e in store.read('stay-R101', after_version=2)]}")
    print(f"  state: {load(store, 'stay-R101')} - the same as the full replay")

    print("\n## Two desks check Nora in at the same moment, both having read stay-R103 at v1\n")
    answers: dict[str, str] = {}
    barrier = threading.Barrier(2)

    def desk(name: str) -> None:
        barrier.wait()
        try:
            answers[name] = f"appended, the stream is now at v{check_in(store, 'stay-R103', name, decided_at=1)}"
        except ConcurrencyConflict as conflict:
            answers[name] = f"refused: {conflict}"

    threads = [threading.Thread(target=desk, args=(name,)) for name in ("desk-1", "desk-2")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for name in sorted(answers):
        print(f"  {name}: {answers[name]}")
    loser = next(name for name, answer in answers.items() if answer.startswith("refused"))
    try:
        check_in(store, "stay-R103", loser)
    except RuleBroken as broken:
        print(f"  {loser} reads again and decides again: {broken}")
    with ENGINE.connect() as connection:
        rows = connection.execute(text("SELECT version, type, data->>'desk' FROM stay_events WHERE stream = 'stay-R103'"
                                       " ORDER BY version")).all()
    print(f"  stay-R103 in the store: {[tuple(row) for row in rows]}")

    print("\n## The upcaster: stay-R101's first event as stored and as read\n")
    with ENGINE.connect() as connection:
        stored = connection.execute(text("SELECT schema, data FROM stay_events WHERE stream = 'stay-R101' AND version = 1")).one()
    read = store.read("stay-R101")[0]
    print(f"  stored: schema {stored.schema}, {stored.data}")
    print(f"  read:   schema {read.schema}, {read.data}")

    print("\n## A projection rebuilt from every event: who is in the house\n")
    started = time.perf_counter()
    streams = sorted({event.stream for event in store.all_events()})
    in_house = [(stream, load(store, stream)[1]["room"]) for stream in streams if load(store, stream)[1]["status"] == "InHouse"]
    print(f"  {in_house} ({len(store.all_events())} events, {(time.perf_counter() - started) * 1000:.0f} ms)")


if __name__ == "__main__":
    main()
