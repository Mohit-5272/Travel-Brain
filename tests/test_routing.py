import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from langgraph.checkpoint.memory import InMemorySaver

import run_agent
from src.graph import graph, runner
from src.agents.hotel_agent import hotel_agent


class Routing(unittest.TestCase):
    def setUp(self):
        self.days = AsyncMock(side_effect=self.day)
        self.summary = Mock(return_value=SimpleNamespace(content="Overview"))
        self.hotel_price = 150
        self.offline = False
        for name in ("flight", "hotel", "weather", "visa"):
            self.enterContext(patch.object(graph, name + "_agent", self.provider(name)))
        self.enterContext(patch("src.agents.itinerary_agent.get_llm", return_value=SimpleNamespace(ainvoke=self.days)))
        self.enterContext(patch("src.agents.final_agent.get_llm", return_value=SimpleNamespace(invoke=self.summary)))
        self.router = self.enterContext(patch("src.agents.router_agent.get_llm"))
        # Exercise local fallback by default. Intent tests supply explicit model replies.
        self.router.return_value.invoke.return_value = SimpleNamespace(content="invalid")
        self.graph = graph.build_graph().compile(checkpointer=InMemorySaver())
        self.enterContext(patch.object(run_agent, "get_travel_graph", return_value=self.graph))
        self.checkpoint = None
        self.first = self.turn("Plan a 5-day trip to Paris from Delhi for 2 people on 2027-05-10")
        self.assertEqual(self.days.call_count, 5)
        self.days.reset_mock()

    def provider(self, name):
        def research(state):
            if self.offline and name == "weather":
                return {"weather_results": ""}
            value = state["destination"] + " " + name
            if name == "hotel":
                value = json.dumps([{"price_per_night_usd": self.hotel_price}])
            return {name + "_results": value}
        return research

    def day(self, messages, **kwargs):
        prompt = messages[-1].content
        day = re.search(r"Day (\d+) of", prompt)[1]
        return SimpleNamespace(content=f"Morning: Café {day}, {prompt.split('User Request: ')[1].splitlines()[0]}",
                               response_metadata={})

    def turn(self, query, streaming=True):
        self.summary.reset_mock()
        with patch.object(run_agent, "emit") as emit:
            run_agent.run_turn(query, "trip", resume=bool(self.checkpoint), expected=self.checkpoint, streaming=streaming)
        events = [call.args[0] for call in emit.call_args_list]
        self.checkpoint = events[-1]["checkpoint_id"]
        self.summary.assert_called_once()
        self.progress = [e for e in events[:-1] if e["status"] == "running"]
        self.nodes = [e["agent"] for e in events[:-1] if e["status"] == "done"]
        if streaming:
            self.assertCountEqual(events[0]["data"]["active_agents"], self.nodes[1:])
            self.assertEqual(self.nodes.count("final"), 1)
        else:
            self.assertEqual(len(events), 1)
        return events[-1]

    def test_agent_level_progress_only(self):
        self.assertEqual(self.progress, [])
        self.assertEqual(self.nodes.count("itinerary"), 1)

    def test_summary_timeout_preserves_trip(self):
        self.summary.side_effect = TimeoutError("private provider message")
        with self.assertLogs("src.agents.final_agent", level="INFO") as logs:
            result = self.turn("Refresh the summary")
        self.assertEqual(result["itinerary"], self.first["itinerary"])
        self.assertIn("Your trip details and current cost estimates are below.", result["answer"])
        self.assertIn("[summary] status=fallback", logs.output[-1])
        self.assertNotIn("private provider message", logs.output[-1])

    def test_llm_first_on_initial_request_and_changed_travelers(self):
        self.checkpoint = None
        self.graph = graph.build_graph().compile(checkpointer=InMemorySaver())
        model = self.router.return_value
        model.invoke.reset_mock()
        model.invoke.return_value = SimpleNamespace(content="flight")
        with patch.object(run_agent, "get_travel_graph", return_value=self.graph):
            for count in (2, 3):
                query = f"flight for {count} people"
                result = self.turn(query)
                self.assertEqual(self.nodes, ["router", "flight", "final"])
                self.assertEqual(result["budget"]["travelers"], count)
                self.assertIn(query, model.invoke.call_args.args[0][-1].content)
                self.assertFalse(result["itinerary"])
        self.assertEqual(model.invoke.call_count, 2)
        self.days.assert_not_called()

    def test_valid_intent_wins_over_keywords(self):
        self.router.return_value.invoke.return_value = SimpleNamespace(content="hotel")
        with patch("src.agents.router_agent._fallback", side_effect=AssertionError):
            result = self.turn("Leave the flights and visa alone. Find somewhere cheaper to sleep.")
        self.assertEqual(self.nodes, ["router", "hotel", "final"])
        self.assertEqual(result["itinerary"], self.first["itinerary"])
        self.router.assert_called_with(agent="router")

    def test_multiple_intents_and_day_edit(self):
        self.router.return_value.invoke.return_value = SimpleNamespace(content="flight+hotel+edit:2")
        result = self.turn("Find a cheaper way there and somewhere to sleep, then redo the second day")
        self.assertCountEqual(self.nodes, ["router", "flight", "hotel", "itinerary", "final"])
        self.assertEqual(result["turn"]["day"], 2)
        self.days.assert_called_once()

    def test_builder_preferences_reach_each_model(self):
        self.router.return_value.invoke.return_value = SimpleNamespace(content="new_plan")
        query = ("Plan a 4-day trip from Singapore to Bali for 2 adults. "
                 "Find one-way flights departing on 2030-01-02. "
                 "Suggest hotels and a day-by-day itinerary. Additional details: "
                 "Keep the trip relaxed and start after 10 am.")
        result = self.turn(query)
        self.assertEqual(result["start_date"], "2030-01-02")
        self.assertEqual(self.days.await_count, 4)
        for call in [self.router.return_value.invoke.call_args, *self.days.await_args_list,
                     self.summary.call_args]:
            self.assertIn(query, call.args[0][-1].content)

    def test_full_intent_and_failure_paths(self):
        model = self.router.return_value
        model.invoke.side_effect = [SimpleNamespace(content="new_plan"), TimeoutError(),
                                    SimpleNamespace(content="hotel+unknown")]
        self.turn("Start over")
        self.assertEqual(len(self.nodes), 7)
        self.turn("flight for 3 people")
        self.assertEqual(self.nodes, ["router", "flight", "final"])
        self.turn("Weather")
        self.assertEqual(self.nodes, ["router", "weather", "final"])

    def test_saved_provider_fare_and_selection(self):
        from datetime import datetime, timezone
        from src.agents.flight_agent import flight_agent
        from src.utils.google_flights import collect_options

        async def quotes(state, params):
            def response(a, b, day, price, number):
                return {"search_parameters": params,
                        "search_metadata": {"created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")},
                        "best_flights": [{"price": price, "departure_token": "test-token",
                            "flights": [{"departure_airport": {"id": a, "time": day + " 09:00"},
                                         "arrival_airport": {"id": b, "time": day + " 11:00"},
                                         "flight_number": number, "travel_class": "Economy"}]}]}
            first = response("DEL", "BOM", "2030-02-01", 300, "AI 100")
            first["best_flights"] += response("DEL", "BOM", "2030-02-01", 400, "AI 200")["best_flights"]
            search = AsyncMock(return_value=first)
            options = await collect_options(state, params, search)
            search.assert_awaited_once_with(params)
            return options

        with patch.object(graph, "flight_agent", flight_agent), \
             patch("src.agents.flight_agent.settings.SERPAPI_API_KEY", "fake"), \
             patch("src.agents.flight_agent.fetch_options", side_effect=quotes) as fetch:
            self.graph = graph.build_graph().compile(checkpointer=InMemorySaver())
            self.checkpoint = None
            with patch.object(run_agent, "get_travel_graph", return_value=self.graph):
                first = self.turn("Plan a 5-day trip from Delhi to Mumbai for 2 adults on 2030-02-01")
                self.assertEqual(first["budget"]["flights_total_usd"], 300)
                self.turn("Use flight option 2")
                saved = self.turn("Refresh the summary")
                self.assertEqual(saved["budget"]["flights_total_usd"], 400)
                self.assertEqual(saved["flight_results_json"]["legs"][0]["segments"][0]["number"], "AI 200")
                self.assertNotIn("test-token", json.dumps(saved))
                fetch.assert_awaited_once()

    def test_research_and_summary(self):
        self.hotel_price = 80
        for name, query in [("hotel", "Find cheaper hotels"), ("flight", "Cheaper flights"),
                            ("weather", "Weather on day 3"), ("hotel", "Change hotels but keep my itinerary"), ("visa", "Visa requirements"),
                            ("summary", "Refresh the summary")]:
            with self.subTest(name=name):
                result = self.turn(query)
                self.assertEqual(self.nodes, ["router"] + ([] if name == "summary" else [name]) + ["final"])
                self.assertEqual(result["turn"]["route"], name)
                self.assertEqual(result["turn"]["itinerary"], "preserve")
                self.assertEqual(result["turn"]["research"], [] if name == "summary" else [name])
                self.assertEqual(result["itinerary"], self.first["itinerary"])
                self.assertIn(result["itinerary"], result["answer"])
                self.assertIn("$320.00", result["answer"])
                self.assertEqual(result["start_date"], "2027-05-10")
                self.assertEqual(result["visa_results"], "Paris visa")
        self.days.assert_not_called()
        self.assertEqual(self.router.return_value.invoke.call_count, 7)

    def test_edit_and_mixed(self):
        for query in ("Change day 3", "find cheaper hotels and update day 3"):
            result = self.turn(query)
            self.assertEqual("hotel" in self.nodes, "hotels" in query)
            self.assertEqual(result["itinerary"], re.sub(r"Morning: Café 3, .*", "Morning: Café 3, " + query,
                                                         self.first["itinerary"]))
        self.assertEqual(self.days.call_count, 2)

    def test_failed_edits(self):
        self.days.side_effect = RuntimeError("offline")
        for query in ("Change day 9", "Edit day 2"):
            result = self.turn(query)
            self.assertEqual(result["itinerary"], self.first["itinerary"])
            self.assertIn("unchanged", result["answer"])
        self.days.assert_called_once()

    def test_rebuild_resize_and_switch(self):
        self.turn("Rebuild the itinerary")
        self.assertEqual(self.nodes, ["router", "itinerary", "final"])
        result = self.turn("Extend the trip to 7 days and check hotels")
        self.assertEqual(len(self.nodes), 7)
        self.assertIn("## Day 7", result["itinerary"])
        self.offline = True
        result = self.turn("Switch to Tokyo and check weather")
        self.assertEqual(len(self.nodes), 7)
        self.assertNotIn("Paris", json.dumps(result))
        self.assertEqual(result["weather_results"], "")

    def test_json_and_direct_runner(self):
        result = self.turn("Update flights and weather", streaming=False)
        self.assertEqual(result["itinerary"], self.first["itinerary"])
        with patch.object(runner, "require"), patch.object(runner, "get_travel_graph", return_value=self.graph):
            direct = runner.run_travel_agent("Summary", "trip")
        for key in ("answer", "itinerary", "destination", "start_date", "visa_results"):
            self.assertEqual(direct[key], result[key])
        self.days.assert_not_called()

    def test_forecast_period_and_local_landmark_are_not_trip_changes(self):
        for query in ("7-day weather forecast", "Weather in July", "Check weather for day 3"):
            result = self.turn(query)
            self.assertEqual(self.nodes, ["router", "weather", "final"])
            self.assertEqual(result["itinerary"], self.first["itinerary"])
            self.assertIn("5-Day Trip Plan", result["answer"])
        result = self.turn("Change day 3 to visit Louvre")
        self.assertEqual(result["destination"], "Paris")
        self.days.assert_called_once()

    def test_parallel_research_and_safe_fallback(self):
        self.turn("Update hotels and flights")
        self.assertCountEqual(self.nodes, ["router", "hotel", "flight", "final"])
        self.router.return_value.invoke.return_value = SimpleNamespace(content="unrecognized")
        result = self.turn("Tell me more")
        self.assertEqual(self.nodes, ["router", "final"])
        self.assertEqual(result["itinerary"], self.first["itinerary"])
        self.days.assert_not_called()

    def test_japan_cheaper_hotels_recalculate_and_survive_weather(self):
        model = Mock()
        model.invoke.side_effect = [
            SimpleNamespace(content=json.dumps({"hotels": [
                {"name": f"Hotel {i}", "price_per_night_usd": price}
                for i, price in enumerate(prices)
            ]}))
            for prices in ([80, 120], ["$50", "USD 70/night", "unknown"], [80, 100], [None])
        ]
        with (
            patch.object(graph, "hotel_agent", hotel_agent),
            patch("src.agents.hotel_agent.tavily_mcp_search", return_value={"results": []}),
            patch("src.agents.hotel_agent.get_llm", return_value=model),
        ):
            self.graph = graph.build_graph().compile(checkpointer=InMemorySaver())
            self.checkpoint = None
            with patch.object(run_agent, "get_travel_graph", return_value=self.graph):
                first = self.turn("Plan a 7-day trip to Japan for 2 people")
                self.assertIn("Hotels (6 nights) | $600.00", first["answer"])
                self.days.reset_mock()
                cheaper = self.turn("Find cheaper hotels")
                self.assertEqual([h["price_per_night_usd"] for h in json.loads(cheaper["hotel_results"])],
                                 [50, 70, None])
                self.assertEqual(first["itinerary"], cheaper["itinerary"])
                self.assertIn("Lowest nightly rate found $50.00", cheaper["answer"])
                self.assertIn("Hotels (6 nights) | $300.00", cheaper["answer"])
                self.assertIn("Buffer (15%) | $276.00", cheaper["answer"])
                self.assertIn("**$2,116.00**", cheaper["answer"])
                weather = self.turn("What is the weather?")
                self.assertIn("Hotels (6 nights) | $300.00", weather["answer"])
                regular = self.turn("Find hotels with a pool")
                self.assertIn("Hotels (6 nights) | $540.00", regular["answer"])
                missing = self.turn("Find cheaper hotels", streaming=False)
                self.assertIn("No usable nightly prices", missing["answer"])
                self.assertIn("assumes $100.00 per night", missing["answer"])
                self.days.assert_not_called()

    def test_fare_survives_cap_and_invalid_selection(self):
        self.turn("Change my budget to $2,000")
        result = self.turn("My return flight costs $800 total")
        self.assertEqual(result["budget"]["flights_total_usd"], 800)
        self.assertEqual(result["budget"]["cap_usd"], 2000)
        other = self.turn("Use flight option 9")
        self.assertIn("option is unavailable", other["answer"])
        self.assertEqual(other["budget"]["flights_total_usd"], 800)
        self.assertEqual(self.turn("Change budget to $2500")["budget"]["flights_total_usd"], 800)
        self.assertIsNone(self.turn("Make it for 3 people")["budget"]["flights_total_usd"])

    def test_budget_changes_reuse_current_data(self):
        self.turn("Change my budget to $2,000")
        self.assertEqual(self.nodes, ["router", "final"])
        for query in ("Find cheaper hotels", "Flights under $400", "Change day 2", "Weather"):
            self.assertEqual(self.turn(query)["budget"]["cap_usd"], 2000)
        self.assertEqual(self.turn("Change my budget to $2,500")["budget"]["cap_usd"], 2500)
        self.assertEqual(self.nodes, ["router", "final"])
        self.assertIsNone(self.turn("Switch to Japan")["budget"]["cap_usd"])

    def test_hotel_extraction_and_summary_call_counts(self):
        hotel_model = Mock()
        hotel_model.invoke.return_value = SimpleNamespace(content='{"hotels":[{"price_per_night_usd":60}]}')
        with (
            patch.object(graph, "hotel_agent", hotel_agent),
            patch("src.agents.hotel_agent.tavily_mcp_search", return_value={"results": []}),
            patch("src.agents.hotel_agent.google_hotels_search", return_value=[]),
            patch("src.agents.hotel_agent.get_llm", return_value=hotel_model),
        ):
            self.graph = graph.build_graph().compile(checkpointer=self.graph.checkpointer)
            with patch.object(run_agent, "get_travel_graph", return_value=self.graph):
                result = self.turn("Find cheaper hotels")
        hotel_model.invoke.assert_called_once()
        self.summary.assert_called_once()
        self.days.assert_not_called()
        self.assertEqual(result["llm_calls"], 3)
        self.assertIn("$240.00", result["answer"])
