"""P15: what happens to one note - acknowledged, handed back later, or dead-lettered - without a broker."""
import unittest

from sqlalchemy.exc import OperationalError

from hotel_booking.notifications.broker import MAX_ATTEMPTS, Delivery, retry_wait_ms
from hotel_booking.notifications.email_service import deliver_one
from hotel_booking.notifications.outbox import CONFIRMED_EVENT, Note

NOTE = Note(9001, CONFIRMED_EVENT, "R101", '{"guestEmail": "maya@example.com"}')


class ListBroker:
    def __init__(self) -> None:
        self.events: list[str] = []

    def acknowledge(self, delivery: Delivery) -> None:
        self.events.append(f"ack {delivery.entry_id}")

    def dead_letter(self, delivery: Delivery, reason: str) -> None:
        self.events.append(f"dead {delivery.entry_id}: {reason}")


def works(delivery: Delivery) -> None:
    pass


def refused(delivery: Delivery) -> None:
    raise RuntimeError("the mail server refused the email for R101")


class DeliveryTests(unittest.TestCase):
    def test_a_note_that_works_is_acknowledged(self) -> None:
        broker = ListBroker()
        self.assertEqual("done", deliver_one(Delivery("1-0", NOTE), broker, works))
        self.assertEqual(["ack 1-0"], broker.events)

    def test_a_failing_note_is_left_pending_until_its_last_attempt(self) -> None:
        broker = ListBroker()
        outcomes = [deliver_one(Delivery("1-0", NOTE, attempt), broker, refused) for attempt in range(1, MAX_ATTEMPTS + 1)]

        self.assertEqual(["retry"] * (MAX_ATTEMPTS - 1) + ["dead"], outcomes)
        self.assertEqual(["dead 1-0: the mail server refused the email for R101"], broker.events,
                         "never acknowledged as if it had worked")

    def test_an_entry_that_is_not_a_note_is_dead_lettered_too(self) -> None:
        broker = ListBroker()
        poison = Delivery("2-0", None, MAX_ATTEMPTS, {"note": "x"})
        self.assertEqual("dead", deliver_one(poison, broker, works))
        self.assertEqual(["dead 2-0: entry 2-0 is not a note: ['note']"], broker.events)

    def test_a_payload_without_a_field_names_the_field(self) -> None:
        broker = ListBroker()

        def missing(delivery: Delivery) -> None:
            raise KeyError("guestEmail")

        deliver_one(Delivery("3-0", NOTE, MAX_ATTEMPTS), broker, missing)
        self.assertEqual(["dead 3-0: the payload has no guestEmail"], broker.events)

    def test_a_database_that_does_not_answer_counts_no_attempt(self) -> None:
        broker = ListBroker()

        def database_down(delivery: Delivery) -> None:
            raise OperationalError("INSERT INTO emails", {}, Exception("connection refused"))

        with self.assertRaises(OperationalError):
            deliver_one(Delivery("4-0", NOTE, MAX_ATTEMPTS), broker, database_down)
        self.assertEqual([], broker.events, "not dead-lettered: the note is fine, the database is not")

    def test_the_wait_doubles_between_attempts(self) -> None:
        self.assertEqual([500, 1000, 2000], [retry_wait_ms(attempts) for attempts in (1, 2, 3)])


if __name__ == "__main__":
    unittest.main()
