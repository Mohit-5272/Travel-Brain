import unittest

from src.utils.hotel_rates import budget_rate, nightly_usd, requests_cheaper_hotels, snippet_rate


class HotelRates(unittest.TestCase):
    def test_mixed_rates(self):
        self.assertEqual(nightly_usd(" US$1,234.50 per night "), 1234.5)
        self.assertEqual(nightly_usd("50 USD"), 50)
        for bad in (True, 0, -10, float("inf"), None, "JPY 8000", "$50-70", "$600 total", "€30"):
            self.assertIsNone(nightly_usd(bad))
        rates = ' [{"price_per_night_usd":"50"}, null, {"price_per_night_usd":70}]'
        self.assertEqual(budget_rate(rates, False)[0], 60)
        self.assertEqual(budget_rate(rates, True)[0], 50)

    def test_snippets(self):
        self.assertIsNone(snippet_rate("Package for $500 per person"))
        self.assertEqual(snippet_rate("Save $10. Rooms from USD 75 per night."), 75)

    def test_cheaper_intent(self):
        self.assertTrue(requests_cheaper_hotels("Find the cheapest hotels"))
        self.assertTrue(requests_cheaper_hotels("Hotels that are cheaper"))
        self.assertFalse(requests_cheaper_hotels("Cheaper flights and hotels with pools"))
