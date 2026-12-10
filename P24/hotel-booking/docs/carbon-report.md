# Carbon, capacity and optimization report (P24)

Every number here is a calculation from assumptions, not a measurement - except where a row names a measurement from an earlier practice. `python tools/carbon.py` recomputes them all; `test_carbon.py` checks the course's worked numbers.

## The course options (functional unit: one successful booking)

| Option | Power, hours | IT kWh | Facility kWh (× PUE 1.50) | Operational kg CO2e (× 0.50) | + embodied 0.08 | Per successful booking (20) |
|---|---|---|---|---|---|---|
| A | 100 W, 8 h | 0.100 × 8 = 0.800 | 1.200 | 0.600 | 0.680 | **0.034** |
| B | 60 W, 8 h | 0.060 × 8 = 0.480 | 0.720 | 0.360 | 0.440 | **0.022** |
| C (homework) | 75 W, 10 h | 0.075 × 10 = 0.750 | 1.125 | 0.5625 | 0.6425 | **0.0321** |

A failed request (402, 409, 503) is not a successful booking and does not count in the divisor.

## Applied to the hotel: one app, or the split of P14 and P16

| Option | Power, hours | Embodied (assumed) | Successful bookings a day (assumed) | kg CO2e a day | Per successful booking |
|---|---|---|---|---|---|
| One app (P13's "stay one app") | 60 W, 24 h | 0.24 | 160 | 1.320 | **0.0083** |
| Split: + a second server for notification and reporting (P14, P16) | 95 W, 24 h | 0.38 | 160 | 2.090 | **0.0131** |

The split costs about 58% more per successful booking. The per-booking figure depends most on the volume: at 40 bookings a day it is 0.033 against 0.052, at 640 it is 0.0021 against 0.0033.

## Assumptions (labelled, each can change the result)

| Assumption | Value | Why it matters |
|---|---|---|
| PUE | 1.50 | a cloud region may be near 1.1, a server room near 2.0 |
| Carbon intensity | 0.50 kg CO2e/kWh | depends on the grid and the hour; varies several-fold between countries |
| Embodied allocation | 0.08 for 8 h (course); 0.24 and 0.38 per day (hotel) | depends on hardware life and how a shared server is divided |
| Average power | 60 W and 35 W for the hotel's servers | a server near idle draws much less than at peak; never measured here |
| Successful bookings | 20 (course), 160 a day (hotel) | the divisor: halving it doubles the per-booking figure |

## Capacity and reliability next to the arithmetic

| Option | Headroom | Booking invariant | Reliability |
|---|---|---|---|
| A / B (course) | unknown: no workload data | must hold either way | unknown |
| Hotel, one app | measured locally: 60 bookings in 4 s answered with a fast card company (P18); one process | exclusion constraint, unchanged | an email failure can restart the booking process (P13, S3) |
| Hotel, split | the same for bookings | unchanged | an email release no longer restarts bookings (P14, S7) |

## Recommendation (conditional)

- For the course's A and B: B, **if** it carries the same workload with headroom and the booking invariant holds; with no workload data that is unknown, so B is a candidate, not a decision.
- For the hotel: keep the split of P14/P16 only while its reason holds - weekly email releases (ADR-009). At 160 bookings a day it costs about 0.005 kg CO2e more per booking; if email changes drop to monthly, return to one app (ADR-009's "what would change our mind").
- Before any real decision: measure the servers' actual power (a metered PDU or the cloud provider's carbon report), the region's real carbon intensity, and a month of booking volume.

```text
Option                    IT kWh  facility kWh  operational kg  total kg  kg per booking
A (course)                 0.800         1.200          0.6000    0.6800          0.0340
B (course)                 0.480         0.720          0.3600    0.4400          0.0220
C (homework)               0.750         1.125          0.5625    0.6425          0.0321
Hotel, one app             1.440         2.160          1.0800    1.3200          0.0083
Hotel, split (P14+P16)     2.280         3.420          1.7100    2.0900          0.0131

The split costs 58% more per successful booking at 160 bookings a day.
  at  40 bookings a day: one app 0.0330, split 0.0523 kg CO2e per booking
  at 160 bookings a day: one app 0.0083, split 0.0131 kg CO2e per booking
  at 640 bookings a day: one app 0.0021, split 0.0033 kg CO2e per booking
```
