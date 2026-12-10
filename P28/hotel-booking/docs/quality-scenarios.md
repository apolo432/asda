# Quality scenarios

## Stakeholders

| Who | What they care about |
|---|---|
| Guest | Finds a free room quickly; never loses a booking |
| Receptionist | Never promises one room twice; can cancel at the desk |
| Hotel manager (domain expert) | Knows the rules; wants deposits and SMS soon |
| Development team | Can change one area without breaking the others |
| Email/SMS and payment providers | Outside systems that can be slow or down |

## S1 · Performance: the free-room search stays fast

| Part | S1 |
|---|---|
| Source | 200 guests |
| Stimulus | They search free rooms for 12–14 Nov |
| Environment | Within one minute, during normal bookings |
| Artifact | The free-room search in BookingService (find_free_rooms) |
| Response | Every guest gets the correct free rooms |
| Measure | p95 response ≤ 1 second (95 of every 100 searches answer within 1 second) |
| Checked in | P08 (cache) and P23 (load test) |

## S2 · Data integrity: one room is never booked twice

| Part | S2 |
|---|---|
| Source | 100 pairs of guests |
| Stimulus | Both guests of a pair book the same room for the same nights |
| Environment | At the same moment, during normal bookings |
| Artifact | BookingService.reserve and the reservation store |
| Response | Exactly one Confirmed reservation per pair; the other guest gets Unavailable |
| Measure | 0 double bookings in 100 pairs |
| Checked in | P09. Not met today: `python main.py --race` shows 2 Confirmed reservations for R7 |

## S3 · Availability: a failed message keeps the booking

| Part | S3 |
|---|---|
| Source | The email provider |
| Stimulus | It stops answering |
| Environment | For 10 minutes, during normal bookings |
| Artifact | BookingService.Reserve and the notification sender |
| Response | Every valid booking is still Accepted and saved; the failed message is reported |
| Measure | 0 lost bookings; every failed message is counted |
| Checked in | P04 (R6 test, done) and P10 |

## S4 · Security: a guest sees only their own reservations

| Part | S4 |
|---|---|
| Source | A guest |
| Stimulus | Tries 100 times to read another guest's reservation |
| Environment | Signed in as themselves, during normal operation |
| Artifact | Looking up a reservation by its id (R5) |
| Response | Every attempt is refused |
| Measure | 0 reservations shown to the wrong guest in 100 attempts |
| Checked in | P21 |
| Status (P27 review) | **Half met.** Changing another guest's reservation is refused (P21, manage token, demonstrated). Reading it is not: GET /reservations/{id} still answers anyone who guesses the id - threat T2 in docs/threat-model.md. The scenario's measure is therefore not met yet; closing it is item 1 of the roadmap (docs/roadmap.md). |

## S5 · Modifiability: SMS without editing BookingService

| Part | S5 |
|---|---|
| Source | The hotel manager |
| Stimulus | Asks for SMS confirmations |
| Environment | During development, as a normal change |
| Artifact | The notification senders and BookingService |
| Response | SMS confirmations work, and BookingService is not edited |
| Measure | BookingService edited 0 times; at most 2 files change |
| Checked in | P04 (SMS sender, done) |

## S6 · Sustainability: searches use less energy

| Part | S6 |
|---|---|
| Source | The development team |
| Stimulus | Runs the same 1,000 searches before and after a change |
| Environment | Same machine and same data for both runs |
| Artifact | The free-room search |
| Response | The same results, with less energy |
| Measure | At least 20% fewer watt-hours per 1,000 completed searches |
| Checked in | P08 and P24 |

## S7 · Release independence: an email change does not restart bookings

| Part | S7 |
|---|---|
| Source | The hotel's marketing team |
| Stimulus | Changes the wording of the confirmation email |
| Environment | Every week, while guests are booking |
| Artifact | The Notifications module and the program that runs it |
| Response | The new email is live the same day; the booking API keeps answering |
| Measure | 0 restarts of the booking API for an email change |
| Checked in | P13 (scored), P14 (built) |
