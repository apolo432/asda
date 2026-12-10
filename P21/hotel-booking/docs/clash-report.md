# A clash, reported

From one run of `python tools/saga_experiment.py` (Linux, Python 3.13, PostgreSQL 16, Redis 7, all servers on one machine), on R101 (Maya, R7, 12-14 November).

| Edit | Based on | Stored then | Answer |
|---|---|---|---|
| Maya's phone: late checkout | {} | {} | 200, version {"A":1} |
| Maya's phone: early check-in | {} | {"A":1} | 409 VersionStale: older |
| The tablet: extra bed | {"B":1} | {"A":1} | 409 EditClash: both kept |
| The tablet, the same edit again | {"B":1} | {"A":1} | 409 EditClash, still one row in clashes |

R101 still says "late checkout"; the clashes table holds both requests for the front desk.

With a timestamp instead, the tablet's clock - if it ran 200 ms fast - would have won, and the late checkout would have disappeared without an error or a log line.

```text
## Step 5 · One counter per machine

  Maya's phone: late checkout, basedOn {}: 200 {"id":"R101","specialRequest":"late checkout","version":{"A":1}}
  Maya's phone: early check-in, basedOn {}: 409 {"title":"VersionStale","status":409,"detail":"Your copy is older than the reservation's: read it again, then make your change."}
  the tablet: extra bed, basedOn {"B": 1}: 409 {"title":"EditClash","status":409,"detail":"This change and the reservation's were made without seeing each other. Both are kept; the front desk will decide."}
  the tablet again, the same edit, basedOn {"B": 1}: 409 {"title":"EditClash","status":409,"detail":"This change and the reservation's were made without seeing each other. Both are kept; the front desk will decide."}
  GET /reservations/R101: 200 {"id":"R101","room":"R7","checkIn":"2026-11-12","checkOut":"2026-11-14","status":"Confirmed","specialRequest":"late checkout","version":{"A":1}}
  clashes: R101 kept 'late checkout' {"A": 1}, other 'extra bed' {"B": 1}
```
