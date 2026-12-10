# tools/carbon.py
"""P24: the capacity and carbon estimate per successful booking, so every number in docs/carbon-report.md
can be recomputed. Every input is an assumption unless a row says it was measured.

    python tools/carbon.py
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Option:
    name: str
    watts: float              # average IT power, W (assumed)
    hours: float              # time it runs, h
    pue: float = 1.50         # facility energy / IT energy (assumed)
    intensity: float = 0.50   # kg CO2e per kWh of electricity (assumed)
    embodied: float = 0.08    # kg CO2e of hardware life allocated to this period (assumed)
    successes: int = 20       # successful bookings in the period


def estimate(option: Option) -> dict[str, float]:
    it_kwh = option.watts / 1000 * option.hours          # W -> kW first, then kWh
    facility_kwh = it_kwh * option.pue
    operational = facility_kwh * option.intensity
    total = operational + option.embodied
    return {"it_kwh": it_kwh, "facility_kwh": facility_kwh, "operational_kg": operational, "total_kg": total,
            "per_booking_kg": total / option.successes}


COURSE = [Option("A (course)", 100, 8), Option("B (course)", 60, 8), Option("C (homework)", 75, 10)]

# The hotel, per day (24 h), with 160 successful bookings a day - an assumption, not a measurement.
# One app: one small server for everything (P13 "stay one app").
# Split: the same server plus a second small one for the notification and reporting services (P14, P16).
HOTEL = [Option("Hotel, one app", 60, 24, embodied=0.24, successes=160),
         Option("Hotel, split (P14+P16)", 60 + 35, 24, embodied=0.24 + 0.14, successes=160)]


def main() -> None:
    print(f"{'Option':<24} {'IT kWh':>7} {'facility kWh':>13} {'operational kg':>15} {'total kg':>9} {'kg per booking':>15}")
    for option in COURSE + HOTEL:
        r = estimate(option)
        print(f"{option.name:<24} {r['it_kwh']:>7.3f} {r['facility_kwh']:>13.3f} {r['operational_kg']:>15.4f} "
              f"{r['total_kg']:>9.4f} {r['per_booking_kg']:>15.4f}")
    one, split = (estimate(option)["per_booking_kg"] for option in HOTEL)
    print(f"\nThe split costs {(split / one - 1) * 100:.0f}% more per successful booking at 160 bookings a day.")
    for bookings in (40, 160, 640):
        a = estimate(Option("", 60, 24, embodied=0.24, successes=bookings))["per_booking_kg"]
        b = estimate(Option("", 95, 24, embodied=0.38, successes=bookings))["per_booking_kg"]
        print(f"  at {bookings:>3} bookings a day: one app {a:.4f}, split {b:.4f} kg CO2e per booking")


if __name__ == "__main__":
    main()
