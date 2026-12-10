# Runbook: notes in notes.dead

> P15 on the course site is a short brief: "observe acknowledgement, redelivery and poison-message recovery with a RabbitMQ demo or an equivalent queue; bound retries; route a poison message to a dead-letter path; document safe replay". Here the queue is the hotel app's own broker (Redis Streams, P12c), and these results were executed, not simulated. A live RabbitMQ run is left to the reader; the table below maps every step to RabbitMQ.

A note lands in `notes.dead` after 4 attempts (waits 500, 1000, 2000 ms between them). Infrastructure failures - broker or database not answering - never put a note there.

1. List them: `python tools/replay_dead.py`. Each line shows the note id, the attempts and the reason.
2. Find the cause from the reason. The reason is the cause until proved otherwise:
   - "the mail server refused ..." - the mail provider, or the address. Fix it with the provider.
   - "the payload has no ..." - the producer broke the contract (docs/notification-contract.md). Fix the booking side; do not edit the entry.
   - "entry ... is not a note" - something that is not the relay wrote to the stream. Find who; delete the entry with `XDEL notes.dead <id>` after reading it.
3. Only after the cause is fixed: `python tools/replay_dead.py --replay`. It republishes every entry that is a note and leaves the rest.
4. Check: `XLEN notes.dead` is 0 (or only the entries you are still investigating), and every replayed note id has a row in `emails`.

Why replay is safe: the email service deduplicates by note id, so a note that was in fact emailed is skipped (case E in docs/delivery-trace.md). Why it is bounded: a replayed note whose cause was not fixed fails 4 more times and returns to notes.dead - it never loops forever.
