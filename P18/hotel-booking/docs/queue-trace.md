# The confirmation email, taken out of the request

All output below comes from one run of `python tools/queue_experiment.py` (Linux, Python 3.13, PostgreSQL 16, Redis 7). The email sender waits 1 second per email (`HOTEL_EMAIL_SECONDS=1`), like a slow mail server. The one-booking timings and the shutdown are measured in-process; the bursts are 30 bookings over HTTP with `tools/burst.py`.

## What the email was costing the guest

Step 1, with the email sent inside the request (`python main.py --no-queue`):

```text
BookingService.reserve(Maya, R7, 1-2 December)
  Accepted in 1.00 s

Sending 30 bookings, one after another...

Accepted: 30
Rejected: 0
Slowest booking: 1.03 s
Total: 30.3 s

GET /stats
{"searches":0,"databaseQueries":90,"cacheHits":0,"cacheMisses":0}
```

The booking itself is a few milliseconds of work; the rest of every request is the mail server. The room was the guest's the moment the reservation committed, and the guest still waited a full second to hear it.

## With a queue in front of the sender

Step 2, the same booking and the same one-second sender, with the queued sender in between:

```text
BookingService.reserve(Maya, R7, 1-2 December)
  Accepted in 0.1 ms
  completed=0  queued=1
```

The email has not been sent yet: it is on the queue, and the worker sends it later. BookingService did not change; only the wiring hands it a different NotificationSender.

## Why an unbounded queue is not the answer

Step 3, a queue big enough that nothing is ever refused (`HOTEL_QUEUE_CAPACITY=10000`):

```text
Sending 30 bookings, one after another...

Accepted: 30
Rejected: 0
Slowest booking: 29 ms
Total: 0.2 s

GET /stats
{"searches":0,"databaseQueries":90,"cacheHits":0,"cacheMisses":0,"notificationsAccepted":30,"notificationsRejected":0,"notificationsCompleted":0,"notificationsQueued":29}
```

Every guest was answered at once, and 29 emails are sitting in memory, waiting for a worker that sends one a second. Nothing refused them. A burst of thirty thousand would leave thirty thousand in memory until the process ran out of memory and took the bookings down with it: a mail-server problem would become a booking outage.

## With a bound, and counted rejections

Step 5, the default bound of 10 and one worker:

```text
Sending 30 bookings, one after another...

Accepted: 30
Rejected: 0
Slowest booking: 31 ms
Total: 0.2 s

GET /stats
{"searches":0,"databaseQueries":90,"cacheHits":0,"cacheMisses":0,"notificationsAccepted":11,"notificationsRejected":19,"notificationsCompleted":0,"notificationsQueued":10}

GET /stats, eleven seconds later
{"searches":0,"databaseQueries":90,"cacheHits":0,"cacheMisses":0,"notificationsAccepted":11,"notificationsRejected":19,"notificationsCompleted":11,"notificationsQueued":0}
```

All 30 bookings succeeded; 19 confirmations were refused on purpose because the queue was full. After the worker caught up: accepted 11 = completed 11 + queued 0. Everything the queue took, it finished.

The three things that are always true: queued never goes above 10; every booking succeeds; accepted = completed + queued once nothing is in flight.

A rejected count above zero in normal running means the bound, the worker count or the sender is wrong, and queued says which: a full queue with a slow sender needs more workers or a faster sender, not a bigger queue.

## What stopping the app does

Step 6, ten confirmations queued, one second each, stopped after three were sent:

```text
Stopping with 10 confirmations accepted and 3 sent so far...
Draining the notification queue: 7 to go
Notification worker stopped.
accepted=10  completed=10  queued=0
accepted == completed + queued: True

Stopping with 10 confirmations accepted and 3 sent so far...
(no drain) Notification worker stopped.
accepted=10  completed=4  queued=6
accepted == completed + queued: True
```

With the drain, nobody is owed an email. Without it, `accepted == completed + queued` is still true at the moment of reading: the six confirmations are still on the queue, counted honestly. They are lost a second later, when the process exits and the queue goes with it, and no counter changes and nothing is logged.

`python main.py` drains on Ctrl+C: it prints `Draining the notification queue...` and then the final counters.

## What this design still loses

The queue lives in the app's memory. A clean shutdown (Ctrl+C, a normal deploy) drains it. A killed process (`kill -9`, a crashed container, a power cut) loses every queued confirmation, while every reservation stays in PostgreSQL: the booking is durable and the email job is not, and nothing records how many guests were owed an email.

The fix is a transactional outbox: write the email job into the database in the same transaction as the booking, so the two are saved or lost together. P17 builds it.
