# ADR-012: Redis Streams stays the hotel's log; Kafka only when its reasons appear

## Status

Accepted, 9 December 2026 (P16). Interpretation of the P16 brief on the hotel project.

## Context

From P16 two programs read the BookingConfirmed notes for different jobs: the notification service (group email) and the reporting service (group reporting). Each needs its own place in the log, must be able to stop and catch up without the other noticing, and reporting must be able to replay the log to rebuild its projection (docs/partition-offset-trace.md).

Three kinds of broker were compared:

| Need | Redis Streams (today) | Kafka (log) | RabbitMQ (work queue) |
|---|---|---|---|
| Several groups reading the same notes independently | yes: consumer groups | yes: consumer groups | one queue per consumer, filled by an exchange; each queue forgets what it delivered |
| Replay from an earlier point | yes: XGROUP SETID | yes: reset offsets | no: a delivered and acknowledged message is gone |
| Order per booking | one stream: total order | per partition: by key | per queue, until redeliveries reorder it |
| Scale beyond one machine | no partitions; one Redis | partitions over many brokers, replicated | clustered queues |
| What the hotel already runs | yes (the cache is Redis too) | a new cluster to run | a new server to run |
| Volume today | a few notes a minute | built for many thousands a second | fine |

## Decision

Keep the notes on Redis Streams, one stream `notes`, one consumer group per kind of reader. Replays reset a group's id; projections deduplicate by note id so a replay has no second effect.

## Consequences

- No new server to run; the two groups already work (P16 evidence).
- One Redis: no partitions, so no spreading of the load, and the stream lives on one disk (appendfsync always, P12c). Losing that disk loses notes not yet read.
- Nothing trims the stream yet, so it grows without limit; a retention rule is needed (P23).
- A work queue (RabbitMQ) would fit a job handed to exactly one worker - sending each email - but not the reporting replay.

## What would change our mind (to Kafka)

- More than one machine's worth of notes, or several hotels writing to one log: partitions by key, spread over brokers.
- A rule that notes must survive the loss of one machine: Kafka's replicated partitions.
- Many more independent readers that replay often over months of history: retention by time on a log built for it.
