from datetime import date
from decimal import Decimal
import json
import unittest

from src.utils.flight_prices import parse_flights, select_flight, user_fare
from src.utils.money import amount, usd


class FlightPrices(unittest.TestCase):
    def setUp(self):
        self.s = dict(origin="Delhi", destination="Japan", travelers=2, pricing={},
                      trip_start_date="2027-05-10", duration_days=5)
        self.option = dict(currency="USD", amount=400, coverage="return", basis="per_person",
                           legs=[{"from": "Delhi", "to": "Japan", "amount": 500},
                                 {"from": "Japan", "to": "Delhi", "amount": 600}])
        self.today = date(2027, 1, 2)

    def select(self, *options, rates=None):
        _, self.s["flight_options"] = parse_flights(json.dumps({"options": options}), self.s)
        return select_flight(self.s, rates or {}, self.today, None)[0]

    def test_journey_totals(self):
        self.assertEqual(self.select(self.option)["high_usd"], 800)
        self.assertEqual(self.select(dict(self.option, basis="party", travelers=2, amount=800))["high_usd"], 800)
        self.assertEqual(self.select(dict(self.option, amount=None))["high_usd"], 2200)
        self.assertEqual(self.select(dict(self.option, high=600))["high_usd"], 1200)
        self.assertEqual(self.select(dict(self.option, high=600), dict(self.option, amount=500))["id"], "2")
        self.s["pricing"]["flight_id"] = "1"
        self.assertEqual(self.select(dict(self.option, amount=900), self.option)["high_usd"], 1800)

    def test_bad_options(self):
        for bad in (None, {}, 4, {"amount": "NaN"}, {"amount": -2}, {"high": 20},
                    {"legs": []}, {"currency": "¥"}, {"basis": "party", "travelers": 3}):
            candidate = dict(self.option, **bad) if isinstance(bad, dict) and bad else bad
            self.assertIsNone(self.select(candidate))
        self.assertIsNone(self.select(dict(self.option, legs=self.option["legs"][:1])))
        self.option["legs"][0]["date"] = "2027-05-01"
        self.assertIsNone(self.select(self.option))

    def test_one_way(self):
        outbound = dict(self.option, coverage="one_way", legs=self.option["legs"][:1])
        self.s["pricing"]["coverage"] = "return"
        self.assertIsNone(self.select(outbound))
        self.s["pricing"]["coverage"] = "one_way"
        self.assertEqual(self.select(outbound)["high_usd"], 800)

    def test_rates(self):
        rates = {"JPY": {"date": "2027-01-01", "per_usd": 150, "source": "user"}}
        option = dict(self.option, amount="60,000", currency="JPY")
        self.assertEqual(self.select(option, rates=rates)["high_usd"], 800)
        self.assertEqual(amount("1,20,000", "INR"), 120000)
        self.assertIsNone(self.select(option))
        for rate, stamp in [(0, "2027-01-01"), (150, "2026-01-01"), ("NaN", "2027-01-01")]:
            rates["JPY"].update(date=stamp, per_usd=rate)
            with self.assertRaises(ValueError):
                usd(Decimal(150), "JPY", rates, self.today)

    def test_user(self):
        self.assertEqual(user_fare("My return flight costs $800 total", self.s)["source"], "user")
        self.assertIsNone(user_fare("flights under $400", self.s))
