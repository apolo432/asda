# Threat model (STRIDE)

> P21 on the course site is a short brief: "assemble C4/UML views and a component/connector contract table; trace reliability, concurrency and polyglot choices to requirements and bounded contexts; model threats and demonstrate an authorization or privacy mitigation with expected and actual evidence". This is my specification of the hotel system as built up to P21.

Assets: guests' bookings, their money at the card company, their personal data (name, email, special request), the hotel's availability.

| # | STRIDE | Threat | Where | Mitigation | Status |
|---|---|---|---|---|---|
| T1 | Tampering, Elevation | A stranger guesses R101 (ids are counted) and cancels Maya's booking or rewrites her special request | DELETE /reservations/{id}, PUT .../special-request | manage token: HMAC of the reservation id, returned on 201, required in Reservation-Token (ADR-015) | **demonstrated below** |
| T2 | Information disclosure | A stranger reads R101's dates and special request ("wheelchair access") | GET /reservations/{id} | require the token for GET too; or return less without it | open: breaks P12's read-your-writes clients, planned for the next major version |
| T3 | Repudiation | A guest says she never cancelled | DELETE | an audit record of every change: who (token key id), what, when, outcome | P22 |
| T4 | Denial of service | A burst of bookings, or a slow card company, takes the API down | POST /reservations | token bucket 10/s; guards around the card company (ADR-013) | done (P18) |
| T5 | Spoofing | A forged note on the broker makes the hotel email a guest | broker | the broker is on the internal network only; poison notes dead-lettered (P15); notes carry no authority to change a booking | partly |
| T6 | Information disclosure | Personal data spread into the log and the projection | broker, report-db | the projection drops guestEmail; retention 13 months for notes (docs/data-product-occupancy.md) | partly |
| T7 | Tampering | Double charge by replaying a booking | card company | request ids: the card company acts once per id (P12c) | done |
| T8 | Elevation | A leaked token key lets anyone mint tokens | HOTEL_TOKEN_KEYS | keys from the environment, rotation with two keys at once (P22); the dev key is only for the laptop | P22 |
| T9 | Spoofing | Database passwords in docker-compose.yml | all PostgreSQL | marked "for your laptop only"; a real deployment uses a secret store | accepted for the course |

## T1 demonstrated

`python tools/threat_demo.py` runs the same attack against the P20 app (no mitigation) and this one. Executed, Linux, Python 3.13, PostgreSQL 16.

| App | Step | Expected | Actual |
|---|---|---|---|
| P20 | Omar rewrites R101's special request | 403 | **200** - rewritten to "please cancel" |
| P20 | Omar cancels R101 by its guessed id | 403 | **204** - Maya's booking cancelled |
| P21 | Omar rewrites R101's special request | 403 | 403 NotYourReservation |
| P21 | Omar cancels R101 by its guessed id | 403 | 403 NotYourReservation |
| P21 | Omar cancels R101 with a made-up token | 403 | 403 NotYourReservation |
| P21 | Maya cancels R101 with her manageToken | 204 | 204 |

Also in `test_tokens.py`: another reservation's token is refused, and a guessed id that does not exist gets the same 403 as one that does - a guesser cannot even learn which ids are taken.

```text
## P20, no mitigation: anybody who guesses R101 owns it

  Maya books: 201 {'id': 'R101', 'status': 'Confirmed', 'notificationFailed': False}
  Omar rewrites R101's special request: expected 403, actual 200 {'id': 'R101', 'specialRequest': 'please cancel', 'version': {'A': 1}}
  Omar cancels R101, a guessed id: expected 403, actual 204 
  Omar cancels R101 with a made-up token: expected 403, actual 404 {'title': 'NotFound', 'status': 404, 'detail': 'There is no confirmed reservation R101.'}
  afterwards, GET /reservations/R101: {'id': 'R101', 'room': 'R7', 'checkIn': '2026-11-12', 'checkOut': '2026-11-14', 'status': 'Cancelled', 'specialRequest': 'please cancel', 'version': {'A': 1}}

## P21, with the manage token

  Maya books: 201 {'id': 'R101', 'status': 'Confirmed', 'notificationFailed': False, 'manageToken': 'k1.dmq0-Rf_bdklQwrfitMezT5ICjh-Bt4KMd9w5Ps4qTU'}
  Omar rewrites R101's special request: expected 403, actual 403 {'title': 'NotYourReservation', 'status': 403, 'detail': 'Changing a reservation needs the manageToken its booking answered with, in the Reservation-Token header.'}
  Omar cancels R101, a guessed id: expected 403, actual 403 {'title': 'NotYourReservation', 'status': 403, 'detail': 'Changing a reservation needs the manageToken its booking answered with, in the Reservation-Token header.'}
  Omar cancels R101 with a made-up token: expected 403, actual 403 {'title': 'NotYourReservation', 'status': 403, 'detail': 'Changing a reservation needs the manageToken its booking answered with, in the Reservation-Token header.'}
  Maya cancels R101 with her token: expected 204, actual 204 
  afterwards, GET /reservations/R101: {'id': 'R101', 'room': 'R7', 'checkIn': '2026-11-12', 'checkOut': '2026-11-14', 'status': 'Cancelled', 'specialRequest': None, 'version': {}}

## Expected and actual

  P20 | Omar rewrites R101's special request | expected 403 | actual 200 | FAIL
  P20 | Omar cancels R101, a guessed id | expected 403 | actual 204 | FAIL
  P20 | Omar cancels R101 with a made-up token | expected 403 | actual 404 | FAIL
  P21 | Omar rewrites R101's special request | expected 403 | actual 403 | pass
  P21 | Omar cancels R101, a guessed id | expected 403 | actual 403 | pass
  P21 | Omar cancels R101 with a made-up token | expected 403 | actual 403 | pass
  P21 | Maya cancels R101 with her token | expected 204 | actual 204 | pass
```
