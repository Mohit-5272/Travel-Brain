import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.agents.router_agent import Intent, router_agent
from src.agents.visa_agent import visa_agent
from src.clients.llm import get_llm
from src.graph.state import initial_state
from src.mcp_servers.remote import google_visa_search
from src.utils.passports import ASK_DESTINATION, ASK_PASSPORT, PASSPORTS, passport_code, read_passport


class PassportTests(unittest.TestCase):
    @patch("src.agents.visa_agent.google_visa_search", return_value=["Example"])
    @patch("src.clients.llm.resolve_groq_api_key", return_value="visa-test-key")
    def test_visa_timeout_allows_trip_to_continue(self, key, search):
        client = get_llm(agent="visa")
        self.assertEqual(client.request_timeout, 10)
        self.assertEqual(client.max_retries, 0)
        state = dict(initial_state("Nationality: Indian"), destination="Japan")
        with patch.object(type(client), "invoke", side_effect=TimeoutError) as invoke, \
                self.assertLogs("src.agents.visa_agent", level="ERROR"):
            result = visa_agent(state)
        invoke.assert_called_once()
        self.assertIn("official embassy", result["visa_results"])

    @patch("src.mcp_servers.remote.SERPAPI_API_KEY", "test")
    @patch("src.agents.visa_agent.google_visa_search", google_visa_search.uncached)
    @patch("src.mcp_servers.remote.get_client")
    @patch("src.agents.visa_agent.get_llm")
    def test_google_visa_mcp(self, llm, client):
        state = dict(initial_state("Nationality: Indian"), destination="Japan")
        session = client.return_value.session.return_value.__aenter__.return_value
        response = SimpleNamespace(isError=False, structuredContent={"result": {"organic_results": [
            None, {"snippet": "Missing URL"}, {"link": "https://example.org", "snippet": "Entry details"}
        ]}})
        session.call_tool = AsyncMock(return_value=response)
        llm.return_value.invoke.return_value.content = "Summary"
        self.assertEqual(visa_agent(state)["llm_calls"], 1)
        llm.assert_called_once_with(agent="visa")
        client.return_value.session.assert_called_once_with("serpapi")
        session.call_tool.assert_awaited_once()
        tool, args = session.call_tool.call_args.args
        self.assertEqual((tool, args["mode"], args["params"]["engine"]), ("search", "complete", "google"))
        self.assertIn("India visiting Japan", args["params"]["q"])
        prompt = llm.return_value.invoke.call_args.args[0][-1].content
        self.assertIn("Source: https://example.org\nEntry details", prompt)
        self.assertNotIn("Missing URL", prompt)

        for payload in ({"organic_results": []}, {"error": "quota exceeded"}):
            response.structuredContent = payload
            with self.assertLogs("src.agents.visa_agent", level="ERROR"):
                result = visa_agent(state)
            self.assertEqual(result["llm_calls"], 0)
            self.assertIn("official embassy", result["visa_results"])
        llm.return_value.invoke.assert_called_once()

    def test_builder_aliases_round_trip(self):
        for code, names in PASSPORTS.items():
            for name in [code, *names]:
                query = f'Plan a trip to Tokyo. Nationality: "{name}". Additional details: Relax.'
                self.assertEqual(read_passport(query)[0], code, name)

    def test_aliases(self):
        for value, code in [
            (" india ", "IND"), ("iNdIaN", "IND"), ("in", "IND"), ("IND", "IND"),
            ("U.S.A.", "USA"), ("American", "USA"), ("British", "GBR"),
            ("United   Kingdom", "GBR"), ("UAE", "ARE"), ("Türkiye", "TUR"),
            ("Cote d'Ivoire", "CIV"), ("South Korean", "KOR"), ("Nepali", "NPL"),
        ]:
            self.assertEqual(passport_code(value), code, value)

    def test_free_text(self):
        for query in ["I'm Indian", "I hold an Indian passport", "Citizen of India",
                      "Indian citizen visiting Japan", "My nationality is Indian.",
                      "Passport issued by India", "Nationality: Indian. Nationality: IN"]:
            self.assertEqual(read_passport(query)[0], "IND", query)
        for query in ["I live in India", "Flights from India to Japan", "What about my passport?"]:
            self.assertIsNone(read_passport(query)[0], query)

    @patch("src.agents.visa_agent.get_llm")
    @patch("src.agents.visa_agent.google_visa_search")
    def test_clarify_before_search(self, search, llm):
        for query in ["Visa for Japan", "Nationality: ", "Nationality: Indain", "Nationality: Korea",
                      "Nationality: Congo", "Nationality: Indian / Canadian",
                      "Nationality: Indian. Passport: British", "Indian and Canadian passports",
                      "I am Indian and Canadian"]:
            state = dict(initial_state(query), origin="Delhi", destination="Japan")
            self.assertEqual(visa_agent(state)["visa_results"], ASK_PASSPORT, query)
        self.assertEqual(visa_agent(initial_state("Nationality: India"))["visa_results"], ASK_DESTINATION)
        search.assert_not_called()
        llm.assert_not_called()

    @patch("src.agents.router_agent._classify", return_value=None)
    @patch("src.agents.visa_agent.get_llm")
    @patch("src.agents.visa_agent.google_visa_search")
    def test_follow_up(self, search, llm, classify):
        state = dict(initial_state("Visa for Japan"), destination="Japan", origin="London", itinerary="Keep me")
        state.update(router_agent(state))
        state.update(visa_agent(state))
        self.assertEqual(state["visa_results"], ASK_PASSPORT)
        classify.return_value = Intent(full=True)
        state["user_query"] = "India"
        state.update(router_agent(state))
        self.assertEqual(state["research_agents"], ["visa"])
        self.assertEqual(state["itinerary"], "Keep me")
        search.return_value = ["Source: https://example.org\nExample"]
        llm.return_value.invoke.return_value.content = "Example"
        state.update(visa_agent(state))
        self.assertIn("India visiting Japan", search.call_args.args[0])
        self.assertNotIn("London", search.call_args.args[0])
        self.assertIn("India (IND)", state["visa_results"])
        state["user_query"] = 'Nationality: "British"'
        state.update(router_agent(state))
        self.assertEqual(state["passport_country"], "GBR")
        self.assertEqual(state["visa_results"], "")
        state["user_query"] = "Nationality: Unknown"
        state.update(router_agent(state))
        self.assertEqual(state["passport_country"], "")
        self.assertEqual(visa_agent(state)["visa_results"], ASK_PASSPORT)
        search.assert_called_once()

    @patch("src.agents.router_agent._classify", return_value=None)
    def test_builder_route_and_first_visa_request(self, classify):
        plan = router_agent(initial_state(
            'Plan a 7-day trip from Dhaka to Tokyo for 2 adults. Find one-way flights departing on '
            '2099-01-02. Suggest hotels and a day-by-day itinerary. Nationality: "British". '
            'Additional details: Include a day trip to Kamakura.'
        ))
        self.assertEqual((plan["origin"], plan["destination"], plan["passport_country"]), ("Dhaka", "Tokyo", "GBR"))
        self.assertEqual(plan["route"], "new_plan")
        self.assertEqual(router_agent(initial_state("Visa for Japan"))["destination"], "Japan")
