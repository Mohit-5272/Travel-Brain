import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from langgraph.checkpoint.memory import InMemorySaver

import run_agent
from src.graph import graph, runner
from src.agents.hotel_agent import hotel_agent


class Routing(unittest.TestCase):
    def setUp(self):
        self.days = Mock(side_effect=self.day)
        self.summary = Mock(return_value=SimpleNamespace(content="Overview"))
        self.hotel_price = 150
        self.offline = False
        for name in ("flight", "hotel", "weather", "visa"):
            self.enterContext(patch.object(graph, name + "_agent", self.provider(name)))
        self.enterContext(patch("src.agents.itinerary_agent.get_llm", return_value=SimpleNamespace(invoke=self.days)))
        self.enterContext(patch("src.agents.final_agent.get_llm", return_value=SimpleNamespace(invoke=self.summary)))
        self.router = self.enterContext(patch("src.agents.router_agent.get_llm"))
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

    def day(self, messages):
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
        self.nodes = [e["agent"] for e in events[:-1]]
        if streaming:
            self.assertCountEqual(events[0]["data"]["active_agents"], self.nodes[1:])
            self.assertEqual(self.nodes.count("final"), 1)
        else:
            self.assertEqual(len(events), 1)
        return events[-1]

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
        self.router.assert_not_called()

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

    def test_hotel_extraction_and_summary_call_counts(self):
        hotel_model = Mock()
        hotel_model.invoke.return_value = SimpleNamespace(content='{"hotels":[{"price_per_night_usd":60}]}')
        with (
            patch.object(graph, "hotel_agent", hotel_agent),
            patch("src.agents.hotel_agent.tavily_mcp_search", return_value={"results": []}),
            patch("src.agents.hotel_agent.get_llm", return_value=hotel_model),
        ):
            self.graph = graph.build_graph().compile(checkpointer=self.graph.checkpointer)
            with patch.object(run_agent, "get_travel_graph", return_value=self.graph):
                result = self.turn("Find cheaper hotels")
        hotel_model.invoke.assert_called_once()
        self.summary.assert_called_once()
        self.days.assert_not_called()
        self.assertEqual(result["llm_calls"], 2)
        self.assertIn("$240.00", result["answer"])
