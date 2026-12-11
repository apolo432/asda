"""P14 - the notification service: its own program, with its own database.

It reads the BookingConfirmed note from the broker (docs/contracts/booking-confirmed.v1.json), records
the note id in its own emails table and sends the email. It knows nothing else of the booking: no table
of the hotel database, no code of Reservations. Marketing releases it without restarting the booking API.

  python notification_service.py     until Ctrl+C

Start it only while the booking app runs with HOTEL_EMAILS_IN_APP=0 (docs/migration-plan.md): one reader
of the broker's group at a time. HOTEL_NOTIFY_PORT (default 5435) is its database, HOTEL_BROKER_PORT
(default 6380) the broker, HOTEL_EMAIL_SECONDS makes the mail server slow.
"""
from __future__ import annotations

import os
import signal
import threading

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import create_engine

from hotel_booking.notifications.broker import RedisStreamBroker
from hotel_booking.notifications.email_service import EmailService
from hotel_booking.notifications.internal import EmailNotificationSender


def main() -> None:
    database = create_engine(
        f"postgresql+psycopg://notify:notify@{os.getenv('HOTEL_NOTIFY_HOST', 'localhost')}:{os.getenv('HOTEL_NOTIFY_PORT', '5435')}/notifications",
        pool_size=1, max_overflow=0, pool_pre_ping=True, connect_args={"connect_timeout": 2})
    port = int(os.getenv("HOTEL_BROKER_PORT", "6380"))
    broker = RedisStreamBroker(lambda: Redis(host=os.getenv("HOTEL_BROKER_HOST", "localhost"), port=port, decode_responses=True,
                                             retry=Retry(NoBackoff(), 0), socket_connect_timeout=2,
                                             socket_timeout=2))
    sender = EmailNotificationSender(send_seconds=float(os.getenv("HOTEL_EMAIL_SECONDS", "0")))
    service = EmailService(database, broker, sender)

    stopped = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    service.start()
    print("Notification service: reading the broker.", flush=True)
    try:
        stopped.wait()
    except KeyboardInterrupt:
        pass
    service.stop()
    print("Notification service stopped.", flush=True)


if __name__ == "__main__":
    main()
