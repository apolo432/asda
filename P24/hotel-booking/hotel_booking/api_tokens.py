"""P21: the manage token - proof that the caller is the one who made the booking.

Reservation ids are counted (R101, R102 ...), so anybody can guess one. Before P21 anybody who guessed
R101 could cancel Maya's booking or rewrite her special request (threat T1 in docs/threat-model.md).
Now a booking answers with a manageToken, and changing the booking needs it back in the
Reservation-Token header.

A token is "<key id>.<HMAC-SHA256 of the reservation id>", so the server stores nothing: it recomputes
the HMAC with the key the token names. Several keys can be known at once - the first one signs, all of
them verify - which is what lets a key be rotated without logging every guest out (P22).
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import os

@dataclass(frozen=True)
class AuditRecord:
    """P22: one change to a booking, or one refused attempt - who (the key that signed the token, or none),
    what, and what the API answered. Never the token itself: whoever reads the audit must not get it."""
    action: str              # cancel, special-request
    reservation_id: str
    key_id: str | None       # k1, k2 ... - which key signed the token that was accepted
    tokenless: bool          # no Reservation-Token at all: an old client
    status: int              # the HTTP status the API answered


TOKEN_MODES = ("optional", "required")  # P22: optional lets old clients in, and records them


# For the laptop only. A real deployment sets HOTEL_TOKEN_KEYS from its secret store.
DEV_KEYS = "k1:dev-only-not-a-secret"


class TokenKeys:
    def __init__(self, keys: list[tuple[str, bytes]]) -> None:
        if not keys:
            raise ValueError("at least one key is needed")
        self._keys = dict(keys)
        self.signing = keys[0][0]

    @classmethod
    def from_text(cls, text: str) -> "TokenKeys":
        """'k2:secret2,k1:secret1' - the first key signs new tokens; every key listed still verifies."""
        pairs = [part.split(":", 1) for part in text.split(",") if part.strip()]
        return cls([(name.strip(), secret.strip().encode()) for name, secret in pairs])

    @classmethod
    def from_environment(cls) -> "TokenKeys":
        return cls.from_text(os.getenv("HOTEL_TOKEN_KEYS", DEV_KEYS))

    def _mac(self, key_id: str, reservation_id: str) -> str:
        digest = hmac.new(self._keys[key_id], reservation_id.encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip("=")

    def issue(self, reservation_id: str) -> str:
        return f"{self.signing}.{self._mac(self.signing, reservation_id)}"

    def verify(self, reservation_id: str, token: str | None) -> str | None:
        """The key id that signed a valid token, or None. compare_digest takes as long for a token that is
        nearly right as for one that is all wrong, so the answer's timing gives nothing away."""
        if not token or "." not in token:
            return None
        key_id, mac = token.split(".", 1)
        if key_id not in self._keys:
            return None
        return key_id if hmac.compare_digest(mac, self._mac(key_id, reservation_id)) else None
