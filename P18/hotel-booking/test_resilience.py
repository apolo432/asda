"""P18: the guards around the card company, and the rate limit, with fake clocks and fake card companies."""
import threading
import unittest
from decimal import Decimal

from fastapi.testclient import TestClient

from hotel_booking.api_resilience import Bulkhead, CircuitBreaker, ResilientCardCompany, RetryBudget, TokenBucket
from hotel_booking.payments import ChargeStatus
from test_api import MAYA, new_app


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class DownCard:
    """A card company that never answers in time: every call is Unavailable."""

    def __init__(self) -> None:
        self.calls = 0

    def charge(self, *args) -> ChargeStatus:
        self.calls += 1
        return ChargeStatus.UNAVAILABLE


class StuckCard:
    """A card company that takes the call and does not answer until it is released."""

    def __init__(self) -> None:
        self.release = threading.Event()

    def charge(self, *args) -> ChargeStatus:
        self.release.wait(5)
        return ChargeStatus.CHARGED


def charge(card) -> ChargeStatus:
    return card.charge("c-R101", "R101", "maya@example.com", Decimal(240))


class BreakerTests(unittest.TestCase):
    def test_three_failures_open_it_and_one_trial_closes_it(self) -> None:
        clock = Clock()
        breaker = CircuitBreaker(failures_to_open=3, open_seconds=10, now=clock)
        for _ in range(3):
            self.assertTrue(breaker.allow())
            breaker.record_failure()
        self.assertEqual("open", breaker.state)
        self.assertFalse(breaker.allow())

        clock.now = 10
        self.assertEqual("half-open", breaker.state)
        self.assertTrue(breaker.allow(), "one trial call")
        self.assertFalse(breaker.allow(), "and only one")
        breaker.record_success()
        self.assertEqual("closed", breaker.state)

    def test_a_failed_trial_opens_it_again(self) -> None:
        clock = Clock()
        breaker = CircuitBreaker(failures_to_open=1, open_seconds=10, now=clock)
        breaker.record_failure()
        clock.now = 10
        breaker.allow()
        breaker.record_failure()
        self.assertEqual("open", breaker.state)


class GuardTests(unittest.TestCase):
    def test_an_open_breaker_stops_calls_reaching_the_card_company(self) -> None:
        down = DownCard()
        card = ResilientCardCompany(down, breaker=CircuitBreaker(failures_to_open=3),
                                    budget=RetryBudget(ratio=0, most=0))
        answers = [charge(card) for _ in range(10)]
        self.assertEqual([ChargeStatus.UNAVAILABLE] * 10, answers)
        self.assertEqual(3, down.calls, "after three failures the other seven fail without a call")
        self.assertEqual(7, card.counts["refusedOpen"])

    def test_retries_stop_when_the_budget_is_spent(self) -> None:
        down = DownCard()
        card = ResilientCardCompany(down, breaker=CircuitBreaker(failures_to_open=100), budget=RetryBudget(ratio=0.2, most=2))
        for _ in range(10):
            charge(card)
        self.assertEqual(3, card.counts["retries"], "2 tokens to start, 1 more earned by ten calls")
        self.assertEqual(13, down.calls)

    def test_a_call_past_its_deadline_is_unavailable_and_keeps_its_bulkhead_slot(self) -> None:
        stuck = StuckCard()
        card = ResilientCardCompany(stuck, deadline_seconds=0.05, bulkhead=Bulkhead(limit=1),
                                    budget=RetryBudget(ratio=0, most=0))
        self.assertEqual(ChargeStatus.UNAVAILABLE, charge(card))
        self.assertEqual(ChargeStatus.UNAVAILABLE, charge(card), "the slow call still holds the only slot")
        self.assertEqual(1, card.counts["refusedFull"])
        stuck.release.set()


class RateLimitTests(unittest.TestCase):
    def test_the_bucket_refills_at_its_rate(self) -> None:
        clock = Clock()
        bucket = TokenBucket(rate=10, burst=2, now=clock)
        self.assertEqual([True, True, False], [bucket.admit() for _ in range(3)])
        clock.now = 0.1
        self.assertTrue(bucket.admit())

    def test_a_refused_booking_is_told_429_with_retry_after(self) -> None:
        client = TestClient(new_app(admit=lambda: False)[0])
        answer = client.post("/reservations", json=MAYA)
        self.assertEqual(429, answer.status_code)
        self.assertEqual("1", answer.headers["Retry-After"])
        self.assertEqual("TooManyRequests", answer.json()["title"])


if __name__ == "__main__":
    unittest.main()
