# Scorecard: what to take out of the hotel app

Plan for next month (an assumption): 4 email changes, 1 booking-rule change.

+ the choice helps the scenario, 0 it changes nothing, − it makes it worse.

| Scenario | Stay one app | Take Payments out | Take Notifications out |
|---|---|---|---|
| S1 · Performance | 0 Search runs exactly as today. | 0 Search touches neither payments nor emails. | 0 Search touches neither payments nor emails. |
| S2 · Data integrity | 0 The exclusion constraint stays in the hotel database. | 0 The exclusion constraint stays in the hotel database. | 0 The constraint stays; the outbox still commits with the reservation. |
| S3 · Availability | 0 A crash in the email loop still takes the booking API down with it. | − A booking would wait on one more program: the payments service, then the card company. | + A crash in the email code no longer stops bookings; the broker test in service-boundaries.md shows bookings already do not wait for emails. |
| S4 · Security | 0 One program to protect, as today. | − One more program on the network to protect - and it handles money. | − One more program and one more database to protect; it holds guests' email addresses. |
| S5 · Modifiability | 0 SMS means editing the Notifications module and releasing everything. | 0 SMS confirmations do not touch payments. | + SMS can be added inside the notification service alone. |
| S6 · Sustainability | + One process and one hotel database running all day. | − One more program running all day for one call per booking. | − One more program and one more database running all day. |
| S7 · Release | − 4 of 5 booking-app restarts a month are for emails. | − Email changes still restart the booking app: Payments is not what changes weekly. | + An email change restarts only the notification service: 1 booking-app restart a month. |

| Cost (counted from the plan) | Stay one app | Take Payments out | Take Notifications out |
|---|---|---|---|
| Restarts of the booking app a month | 5 | 5 | 1 |
| Programs to start, update and watch | 1 | 2 | 2 |
| Hotel databases to run and back up | 1 | 1 or 2 | 2 |
| Programs a booking waits on | 2: hotel database, card company | 3: + the payments service | 2: unchanged |
| New contracts between the hotel's own programs, each with its own tests | 0 | 1: charge and refund | 1: the note |

Winner: take Notifications out - it wins on S3, S5 and S7, pays on S4 and S6, and leaves the path a booking waits on unchanged. Taking Payments out only costs: it makes S3, S4, S6 and S7 worse and helps nothing.
