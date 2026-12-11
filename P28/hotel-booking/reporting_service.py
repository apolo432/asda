"""P16 - the reporting service: a second consumer group on the same log as the email service.

It reads every BookingConfirmed note from the stream notes in the group "reporting", with its own place
in the log, and keeps the nights projection (hotel_booking/reporting/projection.py) in its own database.
Stopping it, or replaying the log into it, changes nothing for the email group.

  python reporting_service.py     until Ctrl+C

HOTEL_REPORT_PORT (default 5436) is its database, HOTEL_BROKER_PORT (default 6380) the broker.

P19: it also answers reads - the read side of CQRS. GET http://localhost:5081/occupancy?start=2026-11-01&end=2026-12-01
gives the nights booked from the projection, and lastNote: the newest note counted. The write side
(POST /reservations on 5080) can be ahead of it; lastNote says how far this answer has got.
HOTEL_REPORT_HTTP_PORT (default 5081) changes the port; HOTEL_REPORT_PAUSED=1 answers reads without reading the log.
"""
from __future__ import annotations

import os
import threading
from datetime import date

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import Engine, create_engine, text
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


def read_side(engine: Engine) -> FastAPI:
    """P19: the projection, for reading. It never asks the hotel database: it may be behind, and says so."""
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.get("/occupancy")
    def occupancy(start: str = "2026-01-01", end: str = "2028-01-01") -> JSONResponse:
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT night, room, room_type, reservation_id FROM nights WHERE night >= :start AND night < :end"
                " ORDER BY night, room"), {"start": date.fromisoformat(start), "end": date.fromisoformat(end)}).all()
            last = connection.execute(text("SELECT max(note_id), max(counted_at) FROM handled_notes")).one()
        return JSONResponse({"nights": [{"night": row.night.isoformat(), "room": row.room, "roomType": row.room_type,
                                         "reservation": row.reservation_id} for row in rows],
                             "lastNote": last[0], "countedAt": last[1].isoformat() if last[1] else None})

    return app


def main() -> None:
    database = create_engine(
        f"postgresql+psycopg://report:report@{os.getenv('HOTEL_REPORT_HOST', 'localhost')}:{os.getenv('HOTEL_REPORT_PORT', '5436')}/reporting",
        pool_size=1, max_overflow=0, pool_pre_ping=True, connect_args={"connect_timeout": 2})
    port = int(os.getenv("HOTEL_BROKER_PORT", "6380"))
    broker = RedisStreamBroker(lambda: Redis(host=os.getenv("HOTEL_BROKER_HOST", "localhost"), port=port, decode_responses=True,
                                             retry=Retry(NoBackoff(), 0), socket_connect_timeout=2,
                                             socket_timeout=2), group=GROUP, consumer="reporting-1")
    service = ReportingService(database, broker)
    if os.getenv("HOTEL_REPORT_PAUSED") == "1":
        # P19 experiment switch: the read side answers, the projection stands still - a consumer that is behind.
        print("Reporting service: reads only; the projection is paused (HOTEL_REPORT_PAUSED=1).", flush=True)
    else:
        print("Reporting service: reading the broker in the group reporting.", flush=True)
        threading.Thread(target=service.run, daemon=True).start()
    # P19: the read side. uvicorn stops on Ctrl+C or SIGTERM; the reader thread stops with the process.
    reads = create_engine(database.url, pool_size=2, max_overflow=0, pool_pre_ping=True)
    uvicorn.run(read_side(reads), host=os.getenv("HOTEL_LISTEN", "localhost"), port=int(os.getenv("HOTEL_REPORT_HTTP_PORT", "5081")),
                log_level="warning")
    service.stop()


if __name__ == "__main__":
    main()
