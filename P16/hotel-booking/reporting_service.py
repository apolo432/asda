"""P16 - the reporting service: a second consumer group on the same log as the email service.

It reads every BookingConfirmed note from the stream notes in the group "reporting", with its own place
in the log, and keeps the nights projection (hotel_booking/reporting/projection.py) in its own database.
Stopping it, or replaying the log into it, changes nothing for the email group.

  python reporting_service.py     until Ctrl+C

HOTEL_REPORT_PORT (default 5436) is its database, HOTEL_BROKER_PORT (default 6380) the broker.
"""
from __future__ import annotations

import os
import signal
import threading

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from hotel_booking.notifications.broker import Delivery, RedisStreamBroker
from hotel_booking.notifications.email_service import deliver_one
from hotel_booking.notifications.outbox import describe, reconnect_quietly
from hotel_booking.reporting.projection import PostgresNights, project

GROUP = "reporting"


class ReportingService:
    def __init__(self, engine: Engine, broker: RedisStreamBroker) -> None:
        self._engine = engine
        self._broker = broker
        self._stopping = threading.Event()

    def _count(self, delivery: Delivery) -> None:
        with Session(self._engine) as session, session.begin():
            project(delivery.note, PostgresNights(session))

    def run(self) -> None:
        failing = False
        ready = False
        while not self._stopping.is_set():
            try:
                if not ready:
                    self._broker.ensure_group()
                    ready = True
                deliveries = self._broker.read()
                for delivery in deliveries:
                    deliver_one(delivery, self._broker, self._count)
            except Exception as error:
                if not failing:
                    print(f"Reporting: {describe(error)} - trying again every second.", flush=True)
                failing = True
                ready = False
                reconnect_quietly(self._broker)
                self._stopping.wait(1)
                continue
            if failing:
                print("Reporting: reading again.", flush=True)
                failing = False
            if not deliveries:
                self._stopping.wait(0.2)

    def stop(self) -> None:
        self._stopping.set()


def main() -> None:
    database = create_engine(
        f"postgresql+psycopg://report:report@localhost:{os.getenv('HOTEL_REPORT_PORT', '5436')}/reporting",
        pool_size=1, max_overflow=0, pool_pre_ping=True, connect_args={"connect_timeout": 2})
    port = int(os.getenv("HOTEL_BROKER_PORT", "6380"))
    broker = RedisStreamBroker(lambda: Redis(host="localhost", port=port, decode_responses=True,
                                             retry=Retry(NoBackoff(), 0), socket_connect_timeout=2,
                                             socket_timeout=2), group=GROUP, consumer="reporting-1")
    service = ReportingService(database, broker)
    signal.signal(signal.SIGTERM, lambda *_: service.stop())
    print("Reporting service: reading the broker in the group reporting.", flush=True)
    try:
        service.run()
    except KeyboardInterrupt:
        pass
    print("Reporting service stopped.", flush=True)


if __name__ == "__main__":
    main()
