import json
import unittest
from unittest.mock import patch

from src.agents.hotel_agent import hotel_agent
from src.agents.router_agent import Intent, router_agent
from src.clients.cache import build_key
from src.mcp_servers.remote import google_hotels_search
from src.mcp_servers.response import ToolResponse
from src.utils.hotel_rates import google_hotel_records, hotel_search_params
from src.utils.trip_budget import turn_budget


class Hotels(unittest.TestCase):
    def setUp(self):
        self.state = dict(destination="Bali", travelers=2, duration_days=4, trip_start_date="2030-01-01",
                          pricing={}, research_agents=["hotel"], user_query="Hotels in Bali", itinerary="saved")
        self.params = hotel_search_params(self.state)
        self.property = {"name": "Example Inn", "property_token": "internal",
                         "rate_per_night": {"extracted_lowest": 80, "extracted_after_taxes_fees": 85},
                         "total_rate": {"extracted_lowest": 255}, "overall_rating": 4.5,
                         "amenities": ["Wi-Fi"], "link": "https://example.org/hotel"}
        self.enterContext(patch("src.agents.hotel_agent.settings.SERPAPI_API_KEY", "test"))

    def data(self, *properties):
        return {"search_parameters": dict(self.params), "properties": properties}

    def test_mcp_and_budget(self):
        payload = self.data(self.property, self.property)
        response = ToolResponse(isError=False, text="", structuredContent={"result": json.dumps(payload)})
        with patch("src.mcp_servers.serpapi.invoke_session_tool", return_value=response) as search, \
             patch("src.clients.cache.get_client") as cache, \
             patch("src.agents.hotel_agent.get_llm") as llm, \
             patch("src.agents.hotel_agent.tavily_mcp_search") as tavily:
            cache.return_value.get.return_value = None
            result = hotel_agent(self.state)
            key, ttl, cached = cache.return_value.setex.call_args.args
            self.assertEqual(key, build_key("serpapi:hotels", (self.params,), {}))
            self.assertEqual(ttl, google_hotels_search.cache_ttl)
            cache.return_value.get.return_value = cached
            self.assertEqual(hotel_agent(self.state)["hotel_results"], result["hotel_results"])
        search.assert_awaited_once_with(
            "serpapi", "search", {"params": self.params, "mode": "complete"}, structured=True
        )
        llm.assert_not_called()
        tavily.assert_not_called()
        self.assertEqual(result["llm_calls"], 0)
        self.assertNotIn("internal", result["hotel_results"])
        hotel, = json.loads(result["hotel_results"])
        self.assertEqual((hotel["price_per_night_usd"], hotel["total_rate_usd"]), (85, 255))
        self.assertEqual(hotel["check_out"], "2030-01-04")
        self.assertEqual(hotel["rating"], 4.5)
        self.assertEqual(hotel["amenities"], ["Wi-Fi"])
        self.assertEqual(turn_budget({**self.state, **result})["hotels_total_usd"], 255)

    def test_no_invented_prices(self):
        for value in [None, 0, -4, True, float("inf"), "EUR 80", "$80 per person"]:
            prop = dict(self.property, rate_per_night={"extracted_lowest": value})
            rows = google_hotel_records(self.data(prop), self.params)
            self.assertIsNone(rows[0]["price_per_night_usd"])
            budget = turn_budget(dict(self.state, hotel_results=rows))
            self.assertIn("assumes", budget["hotel_basis"])
            self.assertEqual(budget["hotel_nightly_usd"], 100)
        for mismatch in ({"currency": "JPY"}, {"adults": 4}, {"check_out_date": "2030-02-01"}):
            data = self.data(self.property)
            data["search_parameters"].update(mismatch)
            self.assertEqual(google_hotel_records(data, self.params), [])

    def test_rounded_provider_totals_only_for_the_matching_stay(self):
        prop = dict(self.property, rate_per_night={"extracted_lowest": 146},
                    total_rate={"extracted_lowest": 437})
        rows = google_hotel_records(self.data(prop), self.params)
        state = dict(self.state, hotel_results=rows, pricing={"hotel_id": "1"})
        self.assertEqual(turn_budget(state)["hotels_total_usd"], 437)
        rows[0]["total_rate_usd"] = 1250
        self.assertEqual(turn_budget(state)["hotels_total_usd"], 438)
        del prop["rate_per_night"]
        state["hotel_results"] = google_hotel_records(self.data(prop), self.params)
        self.assertIn("assumes", turn_budget(state)["hotel_basis"])

    def test_incomplete_and_failed_search_falls_back_once(self):
        for change in ({"duration_days": 1}, {"travelers": 0}, {"trip_start_date": "invalid"},
                       {"pricing": {"approximate_date": True}}, {"pricing": {"unsupported_passengers": True}}, {}):
            with self.subTest(change=change), \
                 patch("src.agents.hotel_agent.google_hotels_search", side_effect=TimeoutError()) as search, \
                 patch("src.agents.hotel_agent.tavily_mcp_search", return_value={"results": []}) as fallback, \
                 patch("src.agents.hotel_agent.extract_hotels_with_llm", return_value=[{"name": "Fallback"}]):
                result = hotel_agent({**self.state, **change})
                fallback.assert_awaited_once()
                self.assertEqual(search.await_count, 0 if change else 1)
                self.assertEqual(result["llm_calls"], 1)
                self.assertEqual(json.loads(result["hotel_results"])[0]["provider"], "Tavily")

    def test_followups_and_occupancy(self):
        with patch("src.agents.router_agent._classify", return_value=Intent(("hotel",))):
            def follow(query):
                return router_agent(dict(self.state, user_query=query))

            plan = follow("Find cheaper hotels for 3 adults and 2 children aged 6 and 9 for 3 nights from 2030-02-02")
            params = hotel_search_params(dict(plan, user_query="Find cheaper hotels"))
            self.assertEqual((params["adults"], params["children"], params["children_ages"]), (3, 2, "6,9"))
            self.assertEqual((params["sort_by"], params["check_out_date"]), (3, "2030-02-05"))
            base = build_key("serpapi:hotels", (self.params,), {})
            for key, value in (("adults", 4), ("check_in_date", "2030-01-02"), ("currency", "JPY")):
                self.assertNotEqual(base, build_key("serpapi:hotels", ({**self.params, key: value},), {}))
            cheaper = dict(self.property, property_token="second", rate_per_night={"extracted_lowest": 60})
            rows = google_hotel_records(self.data(self.property, cheaper), self.params)
            self.state["hotel_results"] = json.dumps(rows)
            picked = follow("Use hotel option 2")
            self.assertEqual(turn_budget({**self.state, **picked})["hotels_total_usd"], 180)
            capped = follow("Hotels under $65 per night")
            self.assertEqual(hotel_search_params(capped)["max_price"], 65)
            self.assertEqual(turn_budget({**self.state, **capped})["hotel_nightly_usd"], 60)
