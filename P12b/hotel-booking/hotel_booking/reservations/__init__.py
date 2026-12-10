# hotel_booking/reservations/__init__.py
"""Reservations: who has which room for which nights. Owns the booking rule, and from P11 the
idempotency keys that make a booking safe to retry."""
from hotel_booking.reservations.booking import BookingResult, BookingService, OverlapRejected, ReservationStore
from hotel_booking.reservations.domain import DateRange, Guest, Reservation, ReservationStatus
from hotel_booking.reservations.idempotency import IdempotencyStore, KeyClaim

__all__ = ["BookingResult", "BookingService", "DateRange", "Guest", "IdempotencyStore", "KeyClaim",
           "OverlapRejected", "Reservation", "ReservationStatus", "ReservationStore"]
