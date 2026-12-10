"""P18: keeping a slow card company from taking the hotel down with it.

Four guards around every call to the card company, and one in front of the booking endpoint:

  deadline         a call that has not answered in time counts as Unavailable for the booking
  retry budget     a failed call is tried once more only while retries stay under 20% of calls
  circuit breaker  after 3 failures in a row, calls fail at once for 10 seconds, then one trial call
  bulkhead         at most 5 calls in flight - an abandoned slow call keeps its place until it ends
  rate limit       POST /reservations takes 10 a second (bursts of 10); the rest are told 429

Unavailable is a status the saga already handles (P12c): the room is let go and a refund is owed, which
voids a charge that arrives late. So a guard never loses money - it only turns waiting into an answer.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as DeadlineExceeded
from decimal import Decimal
from typing import Callable, TypeVar

from hotel_booking.payments import CardCompany, ChargeStatus, RefundStatus

T = TypeVar("T")


class CircuitBreaker:
    """closed: calls go through. open: calls fail at once. half-open: one trial call decides."""

    def __init__(self, failures_to_open: int = 3, open_seconds: float = 10,
                 now: Callable[[], float] = time.monotonic) -> None:
        self._failures_to_open = failures_to_open
        self._open_seconds = open_seconds
        self._now = now
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at: float | None = None
        self._trial_running = False

    @property
    def state(self) -> str:
        with self._lock:
            return self._state()

    def _state(self) -> str:
        if self._opened_at is None:
            return "closed"
        return "half-open" if self._now() - self._opened_at >= self._open_seconds else "open"

    def allow(self) -> bool:
        with self._lock:
            state = self._state()
            if state == "closed":
                return True
            if state == "half-open" and not self._trial_running:
                self._trial_running = True
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._trial_running = False

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._trial_running or self._failures >= self._failures_to_open:
                self._opened_at = self._now()
            self._trial_running = False


class Bulkhead:
    """At most `limit` calls in flight; a call that would be one too many is refused, not queued."""

    def __init__(self, limit: int = 5) -> None:
        self._slots = threading.BoundedSemaphore(limit)

    def try_enter(self) -> bool:
        return self._slots.acquire(blocking=False)

    def leave(self) -> None:
        self._slots.release()


class RetryBudget:
    """Retries may add at most `ratio` of the calls: every call earns `ratio` of a token, a retry spends one.
    When the card company is failing everywhere, the budget runs dry and retries stop amplifying the load."""

    def __init__(self, ratio: float = 0.2, most: float = 5) -> None:
        self._ratio = ratio
        self._most = most
        self._tokens = most
        self._lock = threading.Lock()

    def earn(self) -> None:
        with self._lock:
            self._tokens = min(self._most, self._tokens + self._ratio)

    def spend(self) -> bool:
        with self._lock:
            if self._tokens >= 1:
                self._tokens -= 1
                return True
            return False


class TokenBucket:
    """The rate limit: `rate` requests a second on average, at most `burst` at once."""

    def __init__(self, rate: float = 10, burst: float = 10, now: Callable[[], float] = time.monotonic) -> None:
        self._rate = rate
        self._burst = burst
        self._now = now
        self._tokens = burst
        self._at = now()
        self._lock = threading.Lock()

    def admit(self) -> bool:
        with self._lock:
            now = self._now()
            self._tokens = min(self._burst, self._tokens + (now - self._at) * self._rate)
            self._at = now
            if self._tokens >= 1:
                self._tokens -= 1
                return True
            return False


class ResilientCardCompany:
    """The card company behind a deadline, a retry budget, a circuit breaker and a bulkhead."""

    def __init__(self, inner: CardCompany, deadline_seconds: float = 1.0, breaker: CircuitBreaker | None = None,
                 bulkhead: Bulkhead | None = None, budget: RetryBudget | None = None) -> None:
        self._inner = inner
        self._deadline = deadline_seconds
        self.breaker = breaker or CircuitBreaker()
        self._bulkhead = bulkhead or Bulkhead()
        self._budget = budget or RetryBudget()
        self._pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="card-call")
        self._lock = threading.Lock()
        self.counts = {"calls": 0, "made": 0, "retries": 0, "deadlineExceeded": 0, "refusedOpen": 0,
                       "refusedFull": 0}

    def charge(self, request_id: str, reservation_id: str, guest_email: str, amount: Decimal) -> ChargeStatus:
        return self._call(lambda: self._inner.charge(request_id, reservation_id, guest_email, amount),
                          ChargeStatus.UNAVAILABLE)

    def refund(self, request_id: str, charge_request: str, reservation_id: str, guest_email: str,
               amount: Decimal) -> RefundStatus:
        return self._call(lambda: self._inner.refund(request_id, charge_request, reservation_id, guest_email, amount),
                          RefundStatus.UNAVAILABLE)

    def _count(self, name: str) -> None:
        with self._lock:
            self.counts[name] += 1

    def _call(self, call: Callable[[], T], unavailable: T) -> T:
        self._count("calls")
        self._budget.earn()
        attempt = 0
        while True:
            attempt += 1
            if not self.breaker.allow():
                self._count("refusedOpen")
                return unavailable
            answer = self._once(call, unavailable)
            if answer is not unavailable:
                self.breaker.record_success()
                return answer
            self.breaker.record_failure()
            # The same request id on a retry: the card company acts on it at most once (P12c).
            if attempt >= 2 or not self._budget.spend():
                return unavailable
            self._count("retries")

    def _once(self, call: Callable[[], T], unavailable: T) -> T:
        if not self._bulkhead.try_enter():
            self._count("refusedFull")
            return unavailable
        self._count("made")
        future = self._pool.submit(call)
        future.add_done_callback(lambda _: self._bulkhead.leave())  # the slot is free when the call really ends
        try:
            return future.result(timeout=self._deadline)
        except DeadlineExceeded:
            self._count("deadlineExceeded")
            return unavailable
