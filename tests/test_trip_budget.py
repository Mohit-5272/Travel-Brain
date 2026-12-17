import unittest
from datetime import date
from langchain_core.messages import AIMessage, HumanMessage

from src.agents.final_agent import compute_budget
from src.utils.budget_input import pricing_for_turn
from src.utils.trip_budget import calculate, render_budget
from src.utils.flight_prices import validate_option


class BudgetTests(unittest.TestCase):
    def test_never_sum_prose(self):
        advice = "Budget $2,000. Economy $400-$600 including $50 fee. Business $12,570."
        self.assertIsNone(compute_budget(advice, "[]", 5, 2)["flights_total_usd"])

    def setUp(self):
        self.state = dict(origin="Delhi", destination="Japan", travelers=2, duration_days=5,
                          hotel_results=[{"price_per_night_usd": 93}])
        self.option = dict(currency="USD", basis="per_person", coverage="return", amount=400,
                           legs=[{"from":"Delhi","to":"Japan"}, {"from":"Japan","to":"Delhi"}])
        self.state["flight_options"] = [validate_option(self.option, self.state, 1)]

    def turn(self, query):
        self.state["user_query"] = query
        self.state["pricing"] = pricing_for_turn(self.state)
        return calculate(self.state, self.state["pricing"]["rates"], date.today())

    def test_japan(self):
        b = self.turn("Plan a trip with a budget of $2,000")
        self.assertEqual(b["flight_allowance"], 267.13)
        self.assertEqual(b["shortfall"], 612.8)
        self.assertEqual(b["maximum"], dict(subtotal=2272, buffer=340.80, total=2612.80))
        self.assertEqual(b["status"], "over")
        self.assertEqual(self.turn("hotels under $90 per night")["cap_usd"], 2000)
        self.assertEqual(self.turn("flights under $400")["cap_usd"], 2000)
        self.assertEqual(self.turn("increase my budget to $2,612.80")["status"], "within")
        self.assertEqual(self.turn("remove the budget")["status"], "no_cap")
        self.assertEqual(self.turn("2000 dollars per person")["cap_usd"], 4000)

    def test_range_and_missing(self):
        self.state["flight_options"][0]["high"] = "600"
        b = self.turn("budget of $3000")
        self.assertEqual(b["status"], "crosses_cap")
        self.assertIn("$800.00 to $1,200.00", render_budget(b))
        self.state["flight_options"] = []
        b = self.turn("weather")
        self.assertEqual(b["status"], "incomplete")
        self.assertIsNone(b["grand_total_usd"])
        self.assertNotIn("Grand Total", render_budget(b))

    def test_legacy(self):
        self.state["messages"] = [HumanMessage(content="Budget of $2,000"),
                                  AIMessage(content="Budget of $999"), HumanMessage(content="Weather")]
        self.assertEqual(self.turn("Weather")["cap_usd"], 2000)
        self.assertIn("question", pricing_for_turn({"user_query": "Budget ¥50000"}))

    def test_category_scope_and_fx(self):
        b = self.turn("Budget of JPY 300,000. 1 USD = 150 JPY")
        self.assertEqual(b["cap_usd"], 2000)
        self.turn("Flights under $400 per person and hotels under $90 per night")
        self.assertEqual(self.state["pricing"]["flight_cap"]["scope"], "per_person")
        self.assertEqual(self.state["pricing"]["hotel_cap"]["amount"], "90")
        self.assertEqual(self.turn("The trip costs $500 more")["cap_usd"], 2000)
        self.assertIn("budget clarification", self.turn("Budget of EUR 1000")["missing"])

    def test_rounding(self):
        self.state["hotel_results"] = [{"price_per_night_usd": 93.01}]
        b = self.turn("summary")
        self.assertEqual(b["maximum"], dict(subtotal=2272.04, buffer=340.81, total=2612.85))
