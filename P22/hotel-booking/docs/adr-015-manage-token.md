# ADR-015: changing a booking needs its manage token

## Status

Accepted, 10 December 2026 (P21). Released compatibly in P22.

## Context

Reservation ids are counted (R101, R102 ...). Until P21 anybody who guessed one could cancel the booking or rewrite its special request: demonstrated against the P20 app (docs/threat-model.md, T1). The hotel has no guest accounts, and adding them is a project of its own.

## Decision

- A 201 answers with manageToken = "<key id>.<HMAC-SHA256(key, reservation id)>". Nothing is stored: the server recomputes it.
- DELETE /reservations/{id} and PUT /reservations/{id}/special-request require it in the Reservation-Token header; otherwise 403 NotYourReservation - the same answer for a wrong token, a missing one and an id that does not exist.
- Keys come from HOTEL_TOKEN_KEYS ("k2:...,k1:..."): the first signs, all verify, so a key can be rotated (P22).

## Consequences

- T1 closed: a guessed id is useless without the token (demonstrated).
- Whoever has the token has the booking: it must be kept like a password - in the confirmation email link, not in logs. A guest who loses it needs the front desk.
- A breaking change for every client that cancels: contract 2.0.0. P22 rehearses releasing it without breaking them at once.
- GET stays open (T2): the guest's booking page and P12's read-your-writes keep working; closing it is the next major version.

## Rejected

- Guest accounts and logins: right in the long run, far bigger than this threat.
- Random (UUID) reservation ids: they make guessing hard but the id is printed on confirmations and shown at the desk - an id is not a secret.
- Storing a random token per reservation: works, but needs a column, a migration and a lookup; the HMAC needs none and rotates by configuration.
