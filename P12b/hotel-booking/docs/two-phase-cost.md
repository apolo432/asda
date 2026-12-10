# What two-phase commit costs

Measured with `python tools/commit_cost.py` (Step 4): the same job - one row in each database - 200 times each way, after 20 to warm up. Linux, PostgreSQL 16, both databases on one machine, fsync on.

| Run | One after the other (median) | Two-phase commit (median) | Two-phase adds |
|-----|------------------------------|---------------------------|----------------|
| 1 | 1.1 ms | 2.3 ms | 1.2 ms |
| 2 | 1.3 ms | 2.6 ms | 1.3 ms |
| 3 | 1.1 ms | 2.2 ms | 1.1 ms |

Why about twice: one after the other writes to disk twice (two commits). Two-phase commit writes five times - two PREPAREs, the decision row, two COMMIT PREPAREDs - and each waits for its own disk. The disk here is fast; on a laptop with Docker Desktop the course measured 5.2 ms against 12.8 ms, the same shape.

What the number does not show: for the whole two-phase exchange the room and the guest's money are locked, not for a moment at the end. With the two databases in different cities, every one of those writes would also wait for the network.

```text
Booking and deposit, 200 times each way, after 20 to warm up:
  one after the other  median 1.1 ms   95th percentile 1.7 ms
  two-phase commit     median 2.3 ms   95th percentile 3.0 ms
Two-phase commit adds 1.2 ms to the median booking.
Booking and deposit, 200 times each way, after 20 to warm up:
  one after the other  median 1.3 ms   95th percentile 1.8 ms
  two-phase commit     median 2.6 ms   95th percentile 3.3 ms
Two-phase commit adds 1.3 ms to the median booking.
Booking and deposit, 200 times each way, after 20 to warm up:
  one after the other  median 1.1 ms   95th percentile 1.5 ms
  two-phase commit     median 2.2 ms   95th percentile 3.1 ms
Two-phase commit adds 1.1 ms to the median booking.
```
