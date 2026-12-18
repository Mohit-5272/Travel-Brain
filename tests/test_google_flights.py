import asyncio
import json
import unittest
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.agents.flight_agent import flight_agent
from src.agents.router_agent import router_agent
from src.graph.runner import trip_result
from src.mcp_servers.flights import FlightSearchError, decode_result
from src.utils.google_flights import airports, collect_options, resolve, search_params
from src.utils.trip_budget import turn_budget


def segment(a, b, departure, arrival, number="AI 123"):
    return {"departure_airport": {"id": a, "time": departure},
            "arrival_airport": {"id": b, "time": arrival},
            "flight_number": number, "airline": "Test Air", "travel_class": "Economy"}


class Flights(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("src.agents.router_agent.get_llm", side_effect=TimeoutError))
        self.state = dict(origin="Delhi", destination="Mumbai", travelers=2, duration_days=5,
                          trip_start_date="2030-01-02", pricing={}, user_query="Find flights")
        self.outbound = {"price": 600, "departure_token": "secret-out",
                         "flights": [segment("DEL", "BOM", "2030-01-02 10:00", "2030-01-02 12:00")]}
        self.inbound = {"price": 600, "booking_token": "secret-in",
                        "flights": [segment("BOM", "DEL", "2030-01-06 13:00", "2030-01-06 15:00")]}

    def response(self, *rows, hours=0):
        stamp = datetime.now(timezone.utc) - timedelta(hours=hours)
        return {"search_parameters": search_params(self.state),
                "search_metadata": {"created_at": stamp.strftime("%Y-%m-%d %H:%M:%S UTC")},
                "other_flights": list(rows)}

    def collect(self, *responses):
        self.search = AsyncMock(side_effect=responses)
        return asyncio.run(collect_options(self.state, search_params(self.state), self.search))

    def test_outbound_only_and_restored_result(self):
        raw = self.response(self.outbound, self.outbound)
        result = SimpleNamespace(isError=False, structuredContent={"result": json.dumps(raw)})
        options = self.collect(decode_result(result))
        self.search.assert_awaited_once()
        params = self.search.await_args.args[0]
        self.assertEqual(params["type"], 2)
        self.assertNotIn("departure_token", params)
        self.assertNotIn("return_date", params)
        self.assertEqual(len(options[0]["legs"]), 1)
        self.assertEqual(options[0]["source"], "provider")
        self.state["flight_options"] = options
        self.state["budget"] = turn_budget(self.state)
        self.assertEqual(self.state["budget"]["flights_total_usd"], 600)
        saved = json.loads(json.dumps(trip_result(self.state, "thread", 0)))
        self.assertNotIn("secret-", json.dumps(saved))
        self.assertEqual(saved["flight_results_json"]["legs"][0]["segments"][0]["from"], "DEL")
        options[0].update(amount="300", high="300", basis="per_person")
        self.assertEqual(turn_budget(self.state)["flights_total_usd"], 600)
        self.state["travelers"] = 3
        self.assertIsNone(turn_budget(self.state)["flights_total_usd"])

    def test_one_way_overnight_connection(self):
        self.state["pricing"]["coverage"] = "one_way"
        row = {"price": 120, "layovers": [{"id": "AMD", "duration": 90}], "flights": [
            segment("DEL", "AMD", "2030-01-02 23:00", "2030-01-03 00:30"),
            segment("AMD", "BOM", "2030-01-03 02:00", "2030-01-03 03:00")]}
        fare = self.collect(self.response(row))[0]
        self.assertEqual(fare["legs"][0]["layover"], "AMD (90 min)")
        self.assertEqual(fare["coverage"], "one_way")
        self.assertNotIn("return_date", self.search.await_args.args[0])
        row["flights"][1]["departure_airport"]["id"] = "JFK"
        self.assertFalse(self.collect(self.response(row)))

    def test_reject_mismatched_or_incomplete_fares(self):
        self.assertFalse(self.collect(self.response()))
        self.assertTrue(self.collect(self.response(dict(self.outbound, departure_token=None))))
        for row in [dict(self.outbound, price=None), self.inbound,
                    dict(self.inbound, flights=[segment("DEL", "BOM", "2030-01-07 12:00", "2030-01-07 14:00")])]:
            self.assertFalse(self.collect(self.response(row)))
        with self.assertRaises(FlightSearchError):
            self.collect(self.response(self.outbound, hours=2))
        response = self.response(self.outbound)
        response["search_parameters"]["adults"] = 1
        with self.assertRaises(FlightSearchError):
            self.collect(response)

    def test_expired_selection_is_researched(self):
        options = self.collect(self.response(self.outbound))
        options[0]["retrieved_at"] = "2020-01-01T00:00:00+00:00"
        self.state.update(flight_options=options, pricing={"flight_id": "1"},
                          itinerary="saved", user_query="Use flight option 1")
        self.assertIsNone(turn_budget(self.state)["flights_total_usd"])
        update = router_agent(self.state)
        self.assertIn("flight", update["research_agents"])
        self.assertNotIn("flight_id", update["pricing"])

    def test_three_options_from_one_search(self):
        rows = [dict(self.outbound, flights=[
            segment("DEL", "BOM", "2030-01-02 10:00", "2030-01-02 12:00", f"AI {i}")])
                for i in range(5)]
        options = self.collect(self.response(*rows))
        self.assertEqual((len(options), self.search.await_count), (3, 1))

    def test_input_and_followups(self):
        plan = router_agent({"user_query": "Flights from DEL to BOM for 2 adults 2030-01-02 to 2030-01-06"})
        params = search_params(plan)
        self.assertNotIn("return_date", params)
        self.assertEqual(plan["duration_days"], 5)
        self.assertEqual(plan["pricing"]["coverage"], "one_way")
        self.assertEqual(params["adults"], 2)
        plan.update(itinerary="saved", user_query="Switch to business class")
        update = router_agent(plan)
        self.assertIn("flight", update["research_agents"])
        self.assertEqual(search_params(update)["travel_class"], 3)
        self.assertEqual(update["destination"], "BOM")
        lower = router_agent({"user_query": "flights from delhi to mumbai for 2030-01-02"})
        self.assertEqual((lower["origin"], lower["destination"], lower["travelers"]), ("Delhi", "Mumbai", 0))
        for bad in ({"destination": "Japan"}, {"trip_start_date": "2020-01-01"},
                    {"travelers": 0}, {"trip_start_date": ""}):
            with self.assertRaises(FlightSearchError):
                search_params({**self.state, **bad})

    def test_tokyo_builder_uses_one_search_for_both_airports(self):
        self.state = router_agent({"user_query": (
            "Plan a 7-day trip from Dhaka to Tokyo for 2 adults. "
            "Find one-way flights departing on 2030-01-02. Suggest hotels and a day-by-day itinerary."
        )})
        rows = [dict(self.outbound, flights=[
            segment("DAC", airport, "2030-01-02 09:00", "2030-01-02 18:00")
        ]) for airport in ("HND", "NRT", "KIX")]
        result = self.response(*rows)
        result["search_parameters"]["arrival_id"] = "NRT, HND"
        options = self.collect(result)
        self.search.assert_awaited_once()
        params = self.search.await_args.args[0]
        self.assertEqual((params["departure_id"], params["arrival_id"]), ("DAC", "HND,NRT"))
        self.assertEqual((params["type"], params["adults"], params["outbound_date"]), (2, 2, "2030-01-02"))
        self.assertEqual([o["legs"][0]["segments"][0]["to"] for o in options], ["HND", "NRT"])
        self.assertEqual(self.state["destination"], "Tokyo")
        result["search_parameters"]["arrival_id"] = "HND,KIX"
        with self.assertRaises(FlightSearchError):
            self.collect(result)

    def test_metro_departures_and_arrivals(self):
        self.state.update(origin="lon", destination="Paris")
        params = search_params(self.state)
        self.assertEqual(set(params["departure_id"].split(",")), {"LCY", "LGW", "LHR", "LTN", "SEN", "STN"})
        self.assertEqual(params["arrival_id"], "CDG,ORY")
        for name in ("New York City", "New York", "NYC"):
            self.assertEqual(set(resolve(name).split(",")), {"EWR", "JFK", "LGA"})
        self.assertEqual(resolve(" tyo "), "HND,NRT")
        self.assertEqual(resolve("Goa"), "GOI,GOX")
        self.assertEqual(resolve("GOA"), "GOA")
        self.assertEqual(resolve("Bangkok"), "BKK,DMK")
        for code in ("BKK", "DXB", "JFK", "HND", "NRT", "DEL"):
            self.assertEqual(resolve(code.lower()), code)
        with self.assertRaises(FlightSearchError):
            search_params(dict(self.state, origin="Tokyo", destination="TYO"))

    def test_all_metro_names_resolve_to_real_airports(self):
        codes, metros = airports()
        for code, metro in metros.items():
            with self.subTest(code=code):
                members = resolve(metro["name"]).split(",")
                self.assertEqual(len(members), len(set(members)))
                self.assertTrue(set(metro["airports"]) <= set(members) <= set(codes))
                if code not in codes:
                    self.assertEqual(resolve(code), resolve(metro["name"]))

    def test_bali_builder_request(self):
        query = ("Plan a 4-day trip from Singapore to Bali for 2 adults. "
                 "Find one-way flights departing on 2030-01-02. "
                 "Keep the total trip budget under $1800 for the group. "
                 "Suggest hotels and a day-by-day itinerary. Additional details: "
                 "Keep it relaxed and visit Ubud on 2030-01-03.")
        plan = router_agent({"user_query": query})
        params = search_params(plan)
        self.assertEqual(plan["duration_days"], 4)
        self.assertEqual(plan["pricing"]["cap"]["amount"], "1800")
        self.assertEqual((params["departure_id"], params["arrival_id"]), ("SIN", "DPS"))
        self.assertEqual(params["outbound_date"], "2030-01-02")
        self.assertEqual(params["adults"], 2)

    def test_no_duration_or_legacy_round_trip_can_trigger_return_lookup(self):
        self.state.update(duration_days=0, itinerary="saved", pricing={"coverage": "return"},
                          user_query="Refresh round-trip flights")
        self.assertEqual(search_params(self.state)["type"], 2)
        plan = router_agent(self.state)
        self.assertEqual(plan["pricing"]["coverage"], "one_way")
        self.assertNotIn("return_date", search_params(plan))
        wrong = self.response(self.outbound)
        wrong["search_parameters"]["type"] = 1
        with self.assertRaises(FlightSearchError):
            self.collect(wrong)

    def diagnostic_run(self, payload):
        search = AsyncMock(return_value=payload)

        @asynccontextmanager
        async def session():
            async def request(params):
                return decode_result(await search(params))
            yield request

        with patch("src.agents.flight_agent.settings.SERPAPI_API_KEY", "SECRET"), \
                patch("src.utils.google_flights.flight_search", session), \
                self.assertLogs("travel.flights", level="INFO") as logs:
            result = flight_agent(self.state)
        output = "\n".join(logs.output)
        self.assertNotIn("SECRET", output)
        self.assertNotIn("secret-out", output)
        self.assertNotIn("SECRET", result["flight_results"])
        return result, output, search

    def test_diagnostics_separate_input_and_provider_errors(self):
        raw = SimpleNamespace(isError=True, structuredContent={"error": "Invalid arrival_id SECRET"})
        result, output, search = self.diagnostic_run(raw)
        search.assert_awaited_once()
        self.assertIn("route=DEL->BOM date=2030-01-02 adults=2 class=1 type=2", output)
        self.assertIn("reason=provider_arrival_id", output)
        self.assertIn("Check the route and dates", result["flight_results"])
        self.state["pricing"]["approximate_date"] = True
        _, output, search = self.diagnostic_run(raw)
        search.assert_not_awaited()
        self.assertIn("reason=input_approximate_date", output)

    def test_diagnostics_report_empty_filtered_and_verified_fares(self):
        data = self.response()
        raw = SimpleNamespace(isError=False, structuredContent=data)
        _, output, _ = self.diagnostic_run(raw)
        self.assertIn("rows=0", output)
        data["other_flights"] = [self.inbound, dict(self.outbound, price=None), {}]
        _, output, _ = self.diagnostic_run(raw)
        self.assertIn("status=empty", output)
        for reason in ("route", "price", "malformed"):
            self.assertIn(f"rejected={reason} count=1", output)
        data["other_flights"].extend([self.outbound, self.outbound])
        result, output, search = self.diagnostic_run(raw)
        search.assert_awaited_once()
        self.assertEqual(len(result["flight_options"]), 1)
        self.assertIn("rejected=duplicate count=1", output)
        self.assertIn("status=completed reason=ok options=1", output)
        data["search_parameters"]["departure_id"] = "SECRET"
        _, output, _ = self.diagnostic_run(raw)
        self.assertIn("reason=mismatch_departure_id", output)

    def test_errors_are_safe(self):
        for message in ["invalid api key", "quota reached"]:
            raw = SimpleNamespace(isError=True, structuredContent={"error": message + " SECRET"})
            with self.assertRaises(FlightSearchError) as caught:
                decode_result(raw)
            self.assertNotIn("SECRET", str(caught.exception))
        with patch("src.agents.flight_agent.settings.SERPAPI_API_KEY", ""):
            self.assertEqual(flight_agent(self.state)["flight_options"], [])
        with patch("src.agents.flight_agent.settings.SERPAPI_API_KEY", "fake"), \
             patch("src.agents.flight_agent.fetch_options", side_effect=TimeoutError()):
            self.assertIn("timed out", flight_agent(self.state)["flight_results"])
