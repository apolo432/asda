# Defense scenarios (P28)

The three scenarios every project must demonstrate, on the hotel. `python tools/defense_demo.py` runs all three in about 15 seconds on empty databases and prints each line below; the output here is from one run on 10 December 2026 (Linux, Python 3.13, PostgreSQL 16, Redis 7, the servers started without Docker - the script does the same with `docker compose`). Every booking waits 0.5 s between its check and its save (HOTEL_SLOW_STEP), so the race and the lost reply happen on every run, not by luck.

## Card 1 · The final room

| | |
|---|---|
| Start | Nora holds R8 for 12-14 Nov; only R7 is free for those nights |
| Action | Maya and Omar ask for R7, 12-14 Nov, at the same moment |
| Visible | Maya: 201 R102 Confirmed. Omar: 409 Unavailable. Free rooms for 12-14 Nov: none |
| Saved | one reservation of R7: (R102, Maya, Confirmed). Omar's attempt left no row and no charge |
| Why | both requests passed the availability check; the exclusion constraint reservations_no_overlap let only one insert through (ADR-003); a Pending reservation already holds the room (ADR-008) |
| Evidence | executed (this run); test F1 (fitness-functions.md); interleaving.md |
| Limitation | the rule lives in one PostgreSQL database; Omar's attempt used up id R103, so ids have gaps (by design, P09) |

```
  start: Nora books R8 for 12-14 Nov: 201 {"id": "R101", "status": "Confirmed", "notificationFailed": false}
  free rooms for 12-14 Nov: 200 {... "rooms": [{"number": "R7", "type": "Standard"}] ...}
  action: Maya and Omar ask for R7, 12-14 Nov, at the same moment
  visible: Maya: 201 {"id": "R102", "status": "Confirmed", "notificationFailed": false}
  visible: Omar: 409 Unavailable
  free rooms for 12-14 Nov now: 200 {... "rooms": [] ...}
  saved: reservations of R7: [('R102', 'Maya', 'R7', 'Confirmed')]
```

## Card 2 · A repeated request after a lost reply

| | |
|---|---|
| Start | R7 and R8 free for 20-21 Nov |
| Action | Omar books R8 with Idempotency-Key k-omar-1; his client gives up after 0.5 s, before the reply; then sends the same request with the same key |
| Visible | first try: no reply. Second try: 201 R104 Confirmed - the same reservation, not a new one |
| Saved | 1 reservation for R8 20-21 Nov; saga run R104 done/Booked; key k-omar-1 -> R104; 1 charge c-R104 |
| Why | the key is claimed in the saga's first transaction; a repeat is answered from the run it produced (ADR-005, ADR-008); the card company sees one request id c-R104 however often it is sent |
| Evidence | executed (this run); retry-trace.md; crash-windows.md W1-W4; tests in test_api.py |
| Limitation | a repeat without the key is a new booking - the contract asks clients to send one (openapi.yaml); keys are kept, not expired (roadmap) |

```
  action: Omar books R8 with Idempotency-Key k-omar-1; his client waits only 0.5 s: no reply - the client gave up waiting
  saved meanwhile: [('R104', 'Confirmed')] - the booking was made, only the reply was lost
  action: the client sends the same request with the same key: 201 {"id": "R104", "status": "Confirmed", "notificationFailed": false}
  saved: 1 reservation for R8 20-21 Nov; saga run [('done', 'Booked')]; key k-omar-1 -> R104; 1 charge c-R104
```

## Card 3 · The notification fails

| | |
|---|---|
| Start | the broker is stopped, so no confirmation note can leave the hotel |
| Action | Maya books R8 for 24-25 Nov; later the broker is started again |
| Visible | 201 R105 Confirmed - the booking does not wait for the email. GET /stats shows pendingNotifications count 1, then 0 once the broker is back |
| Saved | while down: outbox note 9004 sent=false, no email row. After: sent=true, one email row for note 9004 |
| Why | the note is written in the booking's own transaction (outbox, ADR-008); the relay and the email service retry every second and pick it up; the email row stops a second send (ADR-011) |
| Evidence | executed (this run); outbox-trace.md; delivery-trace.md; crash-windows.md |
| Limitation | notificationFailed stays false: the guest is not told the email is late, only staff see it on /stats. One crash window (W5) can send the email twice; a lost broker disk loses unread notes (W7) |

```
  start: the broker is stopped, so no confirmation note can leave the hotel
  action: Maya books R8 for 24-25 Nov: 201 {"id": "R105", "status": "Confirmed", "notificationFailed": false}
  visible: GET /reservations/R105: 200 {"id": "R105", "room": "R8", ... "status": "Confirmed", ...}
  visible: GET /stats pendingNotifications: {'count': 1, 'oldestSeconds': 2.0}
  saved: outbox [(9004, 'BookingConfirmed', False)]; emails []
  action: the broker is started again
  visible: GET /stats pendingNotifications: {'count': 0, 'oldestSeconds': None}
  saved: outbox [(9004, 'BookingConfirmed', True)]; emails [(9004,)]

  app log lines about the broker:
    Email service: the broker did not answer - trying again every second.
    Relay: the broker did not answer - trying again every second.
    Relay: publishing again.
```

## The same by hand, with curl

```bash
docker compose down -v && docker compose up -d --wait
HOTEL_SLOW_STEP=0.5 python main.py &
B='{"guestName":"%s","guestEmail":"%s@example.com","room":"R7","checkIn":"2026-11-12","checkOut":"2026-11-14"}'
curl -s localhost:5080/reservations -H 'Content-Type: application/json' -d "$(printf "$B" Maya maya)" &
curl -s localhost:5080/reservations -H 'Content-Type: application/json' -d "$(printf "$B" Omar omar)"; wait
curl -s -m 0.5 localhost:5080/reservations -H 'Content-Type: application/json' -H 'Idempotency-Key: k-1' \
  -d '{"guestName":"Omar","guestEmail":"omar@example.com","room":"R8","checkIn":"2026-11-20","checkOut":"2026-11-21"}'
curl -s localhost:5080/reservations -H 'Content-Type: application/json' -H 'Idempotency-Key: k-1' \
  -d '{"guestName":"Omar","guestEmail":"omar@example.com","room":"R8","checkIn":"2026-11-20","checkOut":"2026-11-21"}'
docker compose stop broker
curl -s localhost:5080/reservations -H 'Content-Type: application/json' \
  -d '{"guestName":"Maya","guestEmail":"maya@example.com","room":"R8","checkIn":"2026-11-24","checkOut":"2026-11-25"}'
curl -s localhost:5080/stats
docker compose start broker; sleep 3; curl -s localhost:5080/stats
```
