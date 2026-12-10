# Partitions, offsets and two consumer groups

> P16 on the course site is a short brief: "explain partitions, independent consumers and replay with a prepared two-partition log, two consumer groups, offsets, a restart and a replay; justify Kafka versus a work queue". No Kafka runs here: the two-partition log is simulated on two Redis streams (`tools/log_lab.py`), and the two groups run on the app's real stream (`tools/groups_experiment.py`). Both were executed (Linux, Python 3.13, PostgreSQL 16, Redis 7). A run on a real Kafka is left to the reader.

## The two-partition log (simulated)

| Rule | What the lab showed |
|---|---|
| A key always goes to the same partition (crc32(key) mod 2) | R101's three events all in lab.p1; R104's and R105's in lab.p0 |
| Order holds inside a partition, not across | R101: Confirmed, SpecialRequestChanged, Cancelled - in that order. Between R101 and R104 there is no order: the email group read all of p0 before p1 |
| Every group has its own offset in every partition | email read up to the end of both; reporting stopped after one record per partition: lag 2 and 2 |
| A restarted group goes on from its offset | reporting-2 read only the four records reporting-1 had not |
| A replay moves one group's offset back | reporting's offset on p1 set to 0: R101's three records again; the email group's offsets did not move |
| A replay must not repeat effects | effects recorded under (key, record): email 6, reporting 6 - the replayed three had no second effect |

## Two groups on the app's own stream

| Step | email group | reporting group | Projection (nights) |
|---|---|---|---|
| Maya books R101 | read, lag 0, one email | read, lag 0, 2 nights of R7 | R7: 2 |
| Reporting stopped, R102 and R103 booked | lag 0, three emails in all | lag 2 | R7: 2 (behind) |
| Reporting started again | unchanged | caught up from its own offset, lag 0 | R7: 4, R8: 2 |
| Replay (XGROUP SETID notes reporting 0) | unchanged, still 3 emails | lag 3, every note "already counted" | R7: 4, R8: 2 (unchanged) |
| Rebuild (TRUNCATE, then replay) | unchanged | every note counted again | R7: 4, R8: 2 (the same) |

Retention: the stream keeps every note until it is trimmed (XTRIM); a replay can only go back as far as the oldest note still kept. In Kafka the same limit is the topic's retention time or size. Nothing trims the hotel's stream today - an open point for P23.

Limitation: the projection counts only BookingConfirmed. A cancelled booking still shows its nights, because no BookingCancelled note exists yet.

## The lab, as run

```text
## Producing: the key decides the partition

  #1 R101 BookingConfirmed       -> lab.p1 1796825166995-0
  #2 R104 BookingConfirmed       -> lab.p0 1796825166995-0
  #3 R101 SpecialRequestChanged  -> lab.p1 1796825166995-1
  #4 R105 BookingConfirmed       -> lab.p0 1796825166995-1
  #5 R104 BookingCancelled       -> lab.p0 1796825166996-0
  #6 R101 BookingCancelled       -> lab.p1 1796825166996-0
  lab.p0: #2 R104 BookingConfirmed, #4 R105 BookingConfirmed, #5 R104 BookingCancelled
  lab.p1: #1 R101 BookingConfirmed, #3 R101 SpecialRequestChanged, #6 R101 BookingCancelled

## The email group reads everything; the reporting group reads one record per partition, then stops

  email: lab.p0 1796825166995-0 #2 R104 BookingConfirmed
  email: lab.p0 1796825166995-1 #4 R105 BookingConfirmed
  email: lab.p0 1796825166996-0 #5 R104 BookingCancelled
  email: lab.p1 1796825166995-0 #1 R101 BookingConfirmed
  email: lab.p1 1796825166995-1 #3 R101 SpecialRequestChanged
  email: lab.p1 1796825166996-0 #6 R101 BookingCancelled
  reporting: lab.p0 1796825166995-0 #2 R104 BookingConfirmed
  reporting: lab.p1 1796825166995-0 #1 R101 BookingConfirmed

  offsets, email:     lab.p0: read up to 1796825166996-0, lag 0; lab.p1: read up to 1796825166996-0, lag 0
  offsets, reporting: lab.p0: read up to 1796825166995-0, lag 2; lab.p1: read up to 1796825166995-0, lag 2

## The reporting group restarts under a new consumer name and goes on from its own offsets

  reporting: lab.p0 1796825166995-1 #4 R105 BookingConfirmed
  reporting: lab.p0 1796825166996-0 #5 R104 BookingCancelled
  reporting: lab.p1 1796825166995-1 #3 R101 SpecialRequestChanged
  reporting: lab.p1 1796825166996-0 #6 R101 BookingCancelled

  offsets, reporting: lab.p0: read up to 1796825166996-0, lag 0; lab.p1: read up to 1796825166996-0, lag 0

## Replay: the reporting group's offset on lab.p1 (where R101 lives) is set back to the start

  reporting: lab.p1 1796825166995-0 #1 R101 BookingConfirmed (seen before: no second effect)
  reporting: lab.p1 1796825166995-1 #3 R101 SpecialRequestChanged (seen before: no second effect)
  reporting: lab.p1 1796825166996-0 #6 R101 BookingCancelled (seen before: no second effect)

  offsets, email:     lab.p0: read up to 1796825166996-0, lag 0; lab.p1: read up to 1796825166996-0, lag 0   (unchanged by the other group's replay)
  effects: email 6, reporting 6 - one per record, replay included
```

## The app's two groups, as run

```text
## 1 · Both groups read Maya's note

  POST docs/requests/maya-r7.json: 201 {"id":"R101","status":"Confirmed","notificationFailed":false}
  app: ['Email for R101 sent (note 9001).']
  reporting: ['Reporting: R101 counted, 2 nights of R7 (note 9001).']
  group email    : read up to 1796825194168-0, lag 0, pending 0
  group reporting: read up to 1796825194168-0, lag 0, pending 0

## 2 · Reporting stopped; two more bookings

  POST docs/requests/nora-r8.json: 201 {"id":"R102","status":"Confirmed","notificationFailed":false}
  POST docs/requests/nora-r7.json: 201 {"id":"R103","status":"Confirmed","notificationFailed":false}
  app: ['Email for R101 sent (note 9001).', 'Email for R102 sent (note 9002).', 'Email for R103 sent (note 9003).']
  group email    : read up to 1796825196400-0, lag 0, pending 0
  group reporting: read up to 1796825194168-0, lag 2, pending 0
  projection: R7: 2 nights

## 3 · Reporting starts again

  reporting: ['Reporting: R102 counted, 2 nights of R8 (note 9002).', 'Reporting: R103 counted, 2 nights of R7 (note 9003).']
  group email    : read up to 1796825196400-0, lag 0, pending 0
  group reporting: read up to 1796825196400-0, lag 0, pending 0
  projection: R7: 4 nights, R8: 2 nights

## 4 · Replay: XGROUP SETID notes reporting 0

  group email    : read up to 1796825196400-0, lag 0, pending 0
  group reporting: read up to 0-0, lag 3, pending 0
  reporting: ['Reporting: note 9001 again: already counted.', 'Reporting: note 9002 again: already counted.', 'Reporting: note 9003 again: already counted.']
  projection: R7: 4 nights, R8: 2 nights   (unchanged)
  app: 3 emails in all - the email group never saw the replay

## 5 · Rebuild: TRUNCATE nights, handled_notes; XGROUP SETID notes reporting 0

  projection after TRUNCATE: none
  reporting: ['Reporting: R101 counted, 2 nights of R7 (note 9001).', 'Reporting: R102 counted, 2 nights of R8 (note 9002).', 'Reporting: R103 counted, 2 nights of R7 (note 9003).']
  projection: R7: 4 nights, R8: 2 nights
  group email    : read up to 1796825196400-0, lag 0, pending 0
  group reporting: read up to 1796825196400-0, lag 0, pending 0
```
