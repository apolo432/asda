"""P23 - Hotel booking: the P22 app with telemetry: a structured log line per request with a trace id, and
the confirmations still owed on GET /stats.
P12: reads that may be a moment old go to a replica of PostgreSQL.
P12c: the confirmation is a row in the booking's own transaction (the outbox); a relay publishes it to
the broker and the email service sends it and records the note's id, so a repeat is skipped. A booking
is a saga: hold the room, take the deposit from the card company, confirm - and make amends when a
later step is refused.

  python main.py             the HTTP API on http://localhost:5080 (HOTEL_PORT changes the port)
  python main.py --demo      the P06 demo, on a list in memory
  python main.py --race      the P06 race, on a list in memory
  python main.py --no-cache          P08 experiment: the cache keeps no copies
  python main.py --no-invalidation   P08 experiment: bookings do not refresh the cache

HOTEL_SLOW_STEP makes every booking wait that many seconds between checking and saving, which is
what makes the race in tools/race_http.py happen on every run instead of now and then.
HOTEL_CRASH_BEFORE_MARK=1 stops the app after the relay has published a note and before it marks it
sent (P12c Step 2).
HOTEL_CRASH_AFTER_CHARGE=1 stops the app after the card company has taken a deposit and before the
saga writes that down (P12c Step 4).
HOTEL_EMAILS_IN_APP=0 (P14) stops the app from reading the broker for emails: the notification service
(python notification_service.py) does it instead. 1, the default, is the P13 behaviour and the way back.
HOTEL_CRASH_BEFORE_ACK=1 stops the app after an email is recorded and before the broker is told (P15).
HOTEL_DB_HOST, HOTEL_REPLICA_HOST, HOTEL_PAYMENTS_HOST, HOTEL_REDIS_HOST and HOTEL_BROKER_HOST name the servers
(localhost by default; the service names db, replica ... inside docker compose). HOTEL_LISTEN is the address the
API listens on: localhost by default, 0.0.0.0 in a container.
HOTEL_EMAIL_REFUSE=R102 makes the mail server refuse that reservation's email, to see it dead-lettered (P15).
HOTEL_CRASH_AFTER_SEND=1 stops the app after an email is sent and before its row in emails commits (P17).
HOTEL_RESILIENCE=0 turns the P18 guards off (1 by default); HOTEL_CARD_SECONDS=3 makes every call to the card
company take that much longer, to see what the guards do (P18).
HOTEL_TOKEN_MODE=optional lets requests without a Reservation-Token through and records them (the expand
step of P22); required (the default) refuses them. HOTEL_TOKEN_KEYS="k2:...,k1:..." rotates the keys.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Callable, TypeVar

import uvicorn
from fastapi.responses import Response
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from hotel_booking.api import CountingReservationStore, Stats, create_app
from hotel_booking.api_cache import AvailabilityCache, RedisKeyValueStore
from hotel_booking.api_reads import ReadAnswer, ReadFrom, ReadYourWrites
from hotel_booking.api_resilience import ResilientCardCompany, TokenBucket
from hotel_booking.api_tokens import AuditRecord
from hotel_booking.api_saga import BookingSaga, HotelWork, InMemorySagaLog, PostgresSagaLog, SagaAnswer
from hotel_booking.notifications import Confirmation, NotificationCounts
from hotel_booking.notifications.broker import Delivery, RedisStreamBroker
from hotel_booking.notifications.email_service import EmailService
from hotel_booking.notifications.internal import EmailNotificationSender
from hotel_booking.notifications.outbox import OutboxNotificationSender, OutboxRelay
from hotel_booking.payments.internal import STARTING_BALANCES, InMemoryCardCompany, PostgresCardCompany
from hotel_booking.reservations import BookingService, DateRange, Guest, IdempotencyStore
from hotel_booking.reservations.internal import (InMemoryIdempotencyStore, InMemoryReservationStore,
                                                 PostgresIdempotencyStore, PostgresReservationStore)
from hotel_booking.rooms import Room
from hotel_booking.rooms.internal import InMemoryFrontDesk, InMemoryRoomCatalog, PostgresFrontDesk, PostgresRoomCatalog

R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")
MAYA = Guest("Maya", "maya@example.com")
OMAR = Guest("Omar", "omar@example.com")
NORA = Guest("Nora", "nora@example.com")

# The wiring: the only app code that imports the internal modules.
CATALOG = InMemoryRoomCatalog([R7, R8])

T = TypeVar("T")


def nov(check_in: int, check_out: int) -> DateRange:
    return DateRange(date(2026, 11, check_in), date(2026, 11, check_out))


def names(rooms: list[Room]) -> str:
    return ", ".join(room.number for room in rooms)


def in_memory_saga(service: BookingService) -> BookingSaga:
    """P12c: the same saga on lists and dictionaries. Nothing is a transaction in memory, so the work
    simply runs; the demo and the race have no crash to recover from."""
    keys, runs = InMemoryIdempotencyStore(), InMemorySagaLog()
    card = InMemoryCardCompany(STARTING_BALANCES)
    return BookingSaga(lambda work: work(HotelWork(service, keys, runs)), card)


def run_demo() -> None:
    store = InMemoryReservationStore()
    email = EmailNotificationSender()
    service = BookingService(CATALOG.all(), store, InMemoryFrontDesk(), email)
    saga = in_memory_saga(service)

    print(f"Free rooms 12-14 Nov: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Maya books R7 12-14 Nov: {saga.book(MAYA, R7, nov(12, 14))}")
    print(f"Omar books R7 13-15 Nov: {saga.book(OMAR, R7, nov(13, 15))}")
    print(f"Nora books R7 14-16 Nov: {saga.book(NORA, R7, nov(14, 16))}")
    print(f"Omar books R8 15-15 Nov: {saga.book(OMAR, R8, nov(15, 15))}")
    print(f"Free rooms 12-14 Nov: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Maya cancels R101: {service.cancel('R101')}")
    print(f"Free rooms 12-14 Nov: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Confirmation emails sent: {email.sent}")


def run_race() -> None:
    store = InMemoryReservationStore()
    # Each request now spends half a second between checking and saving.
    service = BookingService(CATALOG.all(), store, InMemoryFrontDesk(), EmailNotificationSender(),
                             slow_step_seconds=0.5)
    saga = in_memory_saga(service)
    stay = nov(12, 14)
    results: dict[str, SagaAnswer] = {}

    print("Maya and Omar both book R7 for 12-14 Nov at the same moment...")
    maya_request = threading.Thread(target=lambda: results.update(Maya=saga.book(MAYA, R7, stay)))
    omar_request = threading.Thread(target=lambda: results.update(Omar=saga.book(OMAR, R7, stay)))
    maya_request.start()
    time.sleep(0.1)  # Omar clicks a moment after Maya
    omar_request.start()
    maya_request.join()
    omar_request.join()

    print(f"Maya: {results['Maya']}")
    print(f"Omar: {results['Omar']}")
    confirmed = store.count_confirmed(R7, stay)
    print(f"Confirmed reservations for R7 on 12-14 Nov: {confirmed}")
    print("Double booking! Both requests checked before either one saved."
          if confirmed > 1 else "Only one guest has R7.")


class NoCopies:
    """Experiment switch --no-cache: a key-value store that keeps nothing, so every search asks PostgreSQL."""

    def get(self, key: str) -> str | None:
        return None

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        pass

    def increment(self, key: str) -> None:
        pass


class CacheWithoutInvalidation(AvailabilityCache):
    """Experiment switch --no-invalidation: the cache as in P08 Step 5, before bookings raised the version."""

    def invalidate(self) -> None:
        pass


class SlowCardCompany:
    """Experiment switch HOTEL_CARD_SECONDS: a card company that takes that much longer to answer.
    The call still goes through in the end - slow is not down."""

    def __init__(self, inner, seconds: float) -> None:
        self._inner = inner
        self._seconds = seconds

    def charge(self, *args):
        time.sleep(self._seconds)
        return self._inner.charge(*args)

    def refund(self, *args):
        time.sleep(self._seconds)
        return self._inner.refund(*args)


class RefusingMailServer:
    """Experiment switch HOTEL_EMAIL_REFUSE=R102: a mail server that refuses one reservation's email."""

    def __init__(self, sender: EmailNotificationSender, reservation_id: str) -> None:
        self._sender = sender
        self._reservation_id = reservation_id

    def send_confirmation(self, confirmation: Confirmation) -> None:
        if confirmation.reservation_id == self._reservation_id:
            raise RuntimeError(f"the mail server refused the email for {confirmation.reservation_id}")
        self._sender.send_confirmation(confirmation)


def host(server: str) -> str:
    return os.getenv(f"HOTEL_{server}_HOST", "localhost")


def run_api() -> None:
    # The wiring for the web app: PostgreSQL, its replica and Redis from docker-compose.yml
    # (HOTEL_DB_PORT, HOTEL_REPLICA_PORT and HOTEL_REDIS_PORT only if 5432, 5433 or 6379 is taken).
    engine = create_engine(f"postgresql+psycopg://hotel:hotel@{host('DB')}:{os.getenv('HOTEL_DB_PORT', '5432')}/hotel")
    rooms = PostgresRoomCatalog(engine).all()
    # P12: the same tables on the replica, through a second engine: one engine is one database.
    replica = create_engine(f"postgresql+psycopg://hotel:hotel@{host('REPLICA')}:{os.getenv('HOTEL_REPLICA_PORT', '5433')}/hotel")
    # P12: how long a guest's own reads stay on the primary after she writes. It must be far longer
    # than the lag you measured in Step 2; HOTEL_READ_YOUR_WRITES_SECONDS changes it.
    own_writes = ReadYourWrites(lambda: datetime.now(timezone.utc),
                                timedelta(seconds=int(os.getenv("HOTEL_READ_YOUR_WRITES_SECONDS", "5"))))
    # P10: the mail server is slow, and the booking does not wait for it. HOTEL_EMAIL_SECONDS makes
    # the sender as slow as a real one. From P12c the email service calls it, not the booking.
    email = EmailNotificationSender(send_seconds=float(os.getenv("HOTEL_EMAIL_SECONDS", "0")))
    stats = Stats()
    # P12c: a cache that stops answering fails within 2 seconds and is not retried, as the broker does, so a
    # booking never waits long for the search cache.
    redis = Redis(host=host("REDIS"), port=int(os.getenv("HOTEL_REDIS_PORT", "6379")), decode_responses=True,
                  socket_connect_timeout=2, socket_timeout=2, retry=Retry(NoBackoff(), 0))
    redis.ping()  # stop here if Redis is not running
    copies = NoCopies() if "--no-cache" in sys.argv else RedisKeyValueStore(redis)
    cache = (CacheWithoutInvalidation if "--no-invalidation" in sys.argv else AvailabilityCache)(copies)
    # Step 1 widens the gap between the check and the save, so the race happens every run.
    slow_step = float(os.getenv("HOTEL_SLOW_STEP", "0"))

    # P12c Step 2: the relay and the email service, each on its own connections - one to the hotel
    # database, one to the broker - so neither ever waits for a connection a request is holding.
    def new_broker() -> RedisStreamBroker:
        # No retries inside the Redis client, and two-second timeouts: a broker that is down shows up
        # in the relay's and the email service's own loops, which say so once and try every second.
        port = int(os.getenv("HOTEL_BROKER_PORT", "6380"))
        return RedisStreamBroker(lambda: Redis(host=host("BROKER"), port=port, decode_responses=True,
                                               retry=Retry(NoBackoff(), 0), socket_connect_timeout=2,
                                               socket_timeout=2))

    def before_mark(note_id: int) -> None:
        # Step 2: the relay dies after the broker has the note and before the outbox says so.
        if os.getenv("HOTEL_CRASH_BEFORE_MARK") == "1":
            print(f"HOTEL_CRASH_BEFORE_MARK: note {note_id} is published and not marked sent - stopping now.",
                  flush=True)
            os._exit(1)

    relay = OutboxRelay(create_engine(engine.url, pool_size=1, max_overflow=0, pool_pre_ping=True),
                        new_broker(), before_mark)
    def before_ack(delivery: Delivery) -> None:
        # P15: the email service dies after the email is recorded and sent, before the broker hears.
        if os.getenv("HOTEL_CRASH_BEFORE_ACK") == "1":
            print(f"HOTEL_CRASH_BEFORE_ACK: entry {delivery.entry_id} is handled and not acknowledged - stopping now.",
                  flush=True)
            os._exit(1)

    def after_send(delivery: Delivery) -> None:
        # P17: the one window where the effect can repeat: the email is out, its record is not committed.
        if os.getenv("HOTEL_CRASH_AFTER_SEND") == "1":
            print(f"HOTEL_CRASH_AFTER_SEND: the email for note {delivery.note.id} is sent and not recorded - "
                  "stopping now.", flush=True)
            os._exit(1)

    refused = os.getenv("HOTEL_EMAIL_REFUSE")
    emails = EmailService(create_engine(engine.url, pool_size=1, max_overflow=0, pool_pre_ping=True),
                          new_broker(), RefusingMailServer(email, refused) if refused else email, before_ack,
                          after_send)

    # P12c Step 3: the card company's database. A stopped one must answer at once, so a booking is
    # refused in two seconds rather than hanging; pool_pre_ping connects afresh after a restart.
    card = PostgresCardCompany(create_engine(
        f"postgresql+psycopg://hotel:hotel@{host('PAYMENTS')}:{os.getenv('HOTEL_PAYMENTS_PORT', '5434')}/payments",
        pool_pre_ping=True, pool_size=20, max_overflow=0, connect_args={"connect_timeout": 2}))
    slow = float(os.getenv("HOTEL_CARD_SECONDS", "0"))
    if slow:
        card = SlowCardCompany(card, slow)
    # P18: the guards. With HOTEL_RESILIENCE=0 the card company is called as in P17, and every booking
    # waits as long as it takes.
    guarded = os.getenv("HOTEL_RESILIENCE", "1") != "0"
    if guarded:
        card = ResilientCardCompany(card)
    limit = TokenBucket(rate=10, burst=10) if guarded else None

    def hotel(work: Callable[[HotelWork], T]) -> T:
        # P12c: one step of the saga is one hotel transaction - the reservations, the keys and saga_runs
        # on one session. It commits when work returns; an exception rolls everything back.
        with Session(engine) as session, session.begin():
            store = PostgresReservationStore(session, rooms)
            service = BookingService(rooms, CountingReservationStore(store, stats), PostgresFrontDesk(session),
                                     OutboxNotificationSender(session), slow_step_seconds=slow_step)
            done = work(HotelWork(service, PostgresIdempotencyStore(session), PostgresSagaLog(session)))
            store.save_changes()
            return done

    def after_charge(charge_request: str) -> None:
        # Step 4: the card company has taken the money, and the saga has not written it down yet.
        if os.getenv("HOTEL_CRASH_AFTER_CHARGE") == "1":
            print(f"HOTEL_CRASH_AFTER_CHARGE: {charge_request} is charged and the run still says room_reserved"
                  " - stopping now.", flush=True)
            os._exit(1)

    def rooms_changed() -> None:
        # P12c: the search cache must not decide a booking. A cache that cannot be reached is said once per
        # step and skipped: the answer it could not clear expires by itself within 30 seconds.
        try:
            cache.invalidate()
        except RedisError:
            print("Search cache: not cleared - a search can be up to 30 seconds old.", flush=True)

    saga = BookingSaga(hotel, card, after_charge, rooms_changed=rooms_changed)

    # P22: the token mode for this instance, and the audit record of every change or refused attempt -
    # one short transaction of its own, after the answer is decided, so a refusal is recorded too.
    token_mode = os.getenv("HOTEL_TOKEN_MODE", "required")

    def pending_notes() -> dict:
        # P23: confirmations owed and not yet emailed: outbox rows with no row in emails. The oldest one's
        # age is the number to watch (the fitness function of P25 proposes 10 minutes).
        # With HOTEL_EMAILS_IN_APP=0 the emails are recorded in the notification service's own database, so
        # here the owed notes are the ones not yet handed to the broker.
        owed = ("NOT EXISTS (SELECT 1 FROM emails e WHERE e.note_id = o.id)" if emails_in_app else "NOT o.sent")
        with engine.connect() as connection:
            count, oldest = connection.execute(text(
                "SELECT count(*), extract(epoch FROM now() - min(created_at)) FROM outbox o WHERE " + owed)).one()
        return {"count": count, "oldestSeconds": round(float(oldest), 1) if oldest is not None else None}

    def write_audit(record: AuditRecord) -> None:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO audit_log (action, reservation_id, key_id, tokenless, status, token_mode)"
                " VALUES (:action, :id, :key, :tokenless, :status, :mode)"),
                {"action": record.action, "id": record.reservation_id, "key": record.key_id,
                 "tokenless": record.tokenless, "status": record.status, "mode": token_mode})

    def unit_of_work(work: Callable[[BookingService, IdempotencyStore], Response]) -> Response:
        # A cancel or a special request: one hotel transaction, committed when work returns. A request
        # that changed nothing commits nothing; an exception rolls it back.
        with Session(engine) as session, session.begin():
            store = PostgresReservationStore(session, rooms)
            answer = work(BookingService(rooms, CountingReservationStore(store, stats), PostgresFrontDesk(session),
                                         OutboxNotificationSender(session)), PostgresIdempotencyStore(session))
            store.save_changes()
            return answer

    # P12: one read, on the database the API asked for. No transaction is committed and nothing is
    # saved: a read changes nothing. If the replica fails to answer - stopped, restarting,
    # refusing connections - the read is asked again on the primary, which always has the answer, and
    # Hotel-Read-From says so.
    def reads(wanted: ReadFrom, work: Callable[[BookingService], Response]) -> ReadAnswer:
        if wanted == ReadFrom.REPLICA:
            try:
                return ReadAnswer(read_on(replica, work), ReadFrom.REPLICA)
            except OperationalError as error:
                # SQLAlchemy's OperationalError is what psycopg raises for a database that cannot be
                # reached or stops mid-query. Anything else is a bug and is not caught. psycopg's
                # message spans several lines, so it is folded into one.
                print(f"The replica did not answer ({' '.join(str(error.orig).split())}); reading from the primary.")
        return ReadAnswer(read_on(engine, work), ReadFrom.PRIMARY)

    def read_on(database: Engine, work: Callable[[BookingService], Response]) -> Response:
        # Closing the session ends the read's implicit transaction without saving anything.
        with Session(database) as session:
            store = PostgresReservationStore(session, rooms)
            return work(BookingService(rooms, CountingReservationStore(store, stats), PostgresFrontDesk(session),
                                       OutboxNotificationSender(session)))

    # P12c Step 4: before the app takes a single request, every booking a crash left halfway is carried
    # on from what saga_runs says - the same code a request runs, so a resumed charge is the same charge.
    for reservation_id, found, ended in saga.resume_unfinished():
        print(f"Recovery: {reservation_id} was {found}, now {ended}.", flush=True)

    # P14: the feature gate of the extraction. The relay always stays: the outbox belongs to the booking.
    # Only one reader of the broker's email group may run, so with the gate at 0 the app leaves the
    # emails to the notification service; at 1 (the default, and the rollback) it sends them itself.
    emails_in_app = os.getenv("HOTEL_EMAILS_IN_APP", "1") != "0"
    relay.start()
    if emails_in_app:
        emails.start()
    else:
        print("Emails: sent by the notification service (HOTEL_EMAILS_IN_APP=0).", flush=True)

    # P12c: the queue in memory is gone, so its four counters on GET /stats stay 0 (deprecated in the
    # contract). The emails table is the record of what was sent now.
    def no_queue() -> NotificationCounts:
        return NotificationCounts(0, 0, 0, 0)

    # Step 4 of P09 starts a second instance with HOTEL_PORT=5081, against the same database.
    try:
        uvicorn.run(create_app(rooms, saga, unit_of_work, reads, own_writes, stats, cache, no_queue,
                               admit=limit.admit if limit else lambda: True,
                               guard_counts=(lambda: {**card.counts, "breaker": card.breaker.state}) if guarded else None,
                               token_mode=token_mode, audit=write_audit, pending_notes=pending_notes),
                    host=os.getenv("HOTEL_LISTEN", "localhost"), port=int(os.getenv("HOTEL_PORT", "5080")))
    finally:
        # Nothing to drain any more: what is owed is in the outbox, and survives the stop.
        relay.stop()
        emails.stop()


if __name__ == "__main__":
    if "--race" in sys.argv:
        run_race()
    elif "--demo" in sys.argv:
        run_demo()
    else:
        run_api()
