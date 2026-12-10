"""P24: the course's worked numbers, recomputed by tools/carbon.py."""
import unittest

from tools.carbon import Option, estimate


class CarbonTests(unittest.TestCase):
    def test_option_a_matches_the_worked_example(self) -> None:
        a = estimate(Option("A", 100, 8))
        self.assertAlmostEqual(0.8, a["it_kwh"])
        self.assertAlmostEqual(1.2, a["facility_kwh"])
        self.assertAlmostEqual(0.60, a["operational_kg"])
        self.assertAlmostEqual(0.68, a["total_kg"])
        self.assertAlmostEqual(0.034, a["per_booking_kg"])

    def test_option_b(self) -> None:
        b = estimate(Option("B", 60, 8))
        self.assertAlmostEqual(0.48, b["it_kwh"])
        self.assertAlmostEqual(0.44, b["total_kg"])
        self.assertAlmostEqual(0.022, b["per_booking_kg"])

    def test_the_homework(self) -> None:
        c = estimate(Option("C", 75, 10))
        self.assertAlmostEqual(0.6425, c["total_kg"])
        self.assertAlmostEqual(0.032125, c["per_booking_kg"])


if __name__ == "__main__":
    unittest.main()
