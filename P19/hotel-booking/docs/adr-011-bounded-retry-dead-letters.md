# ADR-011: emails are retried a bounded number of times, then dead-lettered

## Status

Accepted, 9 December 2026 (P15). Interpretation of the P15 brief on the hotel project.

## Context

Since P12c the email service retries everything: a note it cannot handle stays pending and is handed back. That is right for a broker or a database that is down, and wrong for a note that can never work - an entry that is not a note, a payload missing a field, an address the mail server always refuses. Such a note was retried forever and every pass started with it again.

## Decision

- Infrastructure failures (broker or database not answering) are not the note's fault: they count no attempt, and the loop waits as before.
- Any other failure counts an attempt. A note is handed back after 500, 1000 and 2000 ms; after the 4th failed attempt it is written to the stream `notes.dead` with its reason and acknowledged.
- The attempt count comes from the broker (times delivered), so it survives a restart of the email service.
- Recovery is by a person: fix the cause, then `tools/replay_dead.py --replay` (docs/dead-letter-runbook.md).

## Consequences

- One bad note no longer holds up the notes behind it (case C: R103 was emailed while the poison entry waited).
- An email can now be late by up to about 3.5 s of retries, and a dead-lettered one until a person replays it.
- notes.dead must be watched: a dead letter is an email a guest is still owed.
- The window "sent, then died before the commit" remains: that note is emailed twice.

## Rejected

- Retry forever: a poison note blocks nothing else now, but would be retried every few seconds for ever, hiding the problem.
- Drop after N attempts: an email owed to a guest would vanish without trace.
- Retry immediately N times: a mail server that is down for a second would turn into dead letters.
