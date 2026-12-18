import asyncio
import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from groq import APIStatusError

from src.agents.itinerary_agent import _log_response, generate_single_day, itinerary_agent
from src.clients.llm import RateLimitedChatGroq, get_llm
from src.clients.groq_limits import GroqItineraryLimiter
from src.config import settings
from src.config.session import Credentials, resolve_groq_api_key, use_credentials


class Itinerary(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(settings, GEMINI_ITINERARY_API_KEY="", GROQ_API_KEY="primary",
                                         GROQ_ITINERARY_API_KEY="dedicated"))
        self.plan = {"duration_days": 1, "user_query": "Plan Paris", "itinerary_mode": "rebuild"}

    def test_server_request_does_not_promote_primary_key_to_session(self):
        import run_agent

        for supplied, itinerary, summary in [(None, "dedicated", "primary"), ("browser", "browser", "browser")]:
            resolved = []

            def capture(*args, **kwargs):
                resolved.extend([resolve_groq_api_key("itinerary"), resolve_groq_api_key("summary")])

            raw = json.dumps({"message": "Plan Paris", "stream": True, "groq_api_key": supplied})
            with patch.dict(os.environ, GROQ_API_KEY="primary"), \
                    patch("sys.stdin", io.StringIO(raw)), patch.object(run_agent, "logging"), \
                    patch.object(run_agent, "run_turn", side_effect=capture):
                run_agent.main()
            self.assertEqual(resolved, [itinerary, summary])

    def test_credential_precedence(self):
        with patch("src.clients.llm.ChatGroq") as chat, patch("src.clients.llm._build_llm") as shared, \
                patch("src.clients.llm.GROQ_ITINERARY_MODEL", "dedicated-model"):
            get_llm()
            self.assertEqual(shared.call_args.args[1], "primary")
            get_llm(agent="itinerary")
            self.assertEqual(chat.call_args.kwargs["api_key"], "dedicated")
            self.assertEqual(chat.call_args.kwargs["max_retries"], 3)
            self.assertEqual(chat.call_args.kwargs["model"], "dedicated-model")
            with use_credentials(Credentials(groq_api_key="session")):
                get_llm(agent="itinerary")
                self.assertEqual(chat.call_args.kwargs["api_key"], "session")
                get_llm()
                self.assertEqual(shared.call_args.args[1], "session")
            with patch.object(settings, "GROQ_ITINERARY_API_KEY", ""):
                get_llm(agent="itinerary")
                self.assertEqual(chat.call_args.kwargs["api_key"], "primary")

    @patch.multiple(settings, GEMINI_ITINERARY_API_KEY="gemini-test", GEMINI_ITINERARY_MODEL="gemini-3.8-flash")
    def test_gemini_only_for_itinerary(self):
        async def request(req):
            self.assertEqual(str(req.url), "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent")
            self.assertEqual(req.headers["x-goog-api-key"], "gemini-test")
            self.assertEqual(req.extensions["timeout"]["read"], 45)
            body = json.loads(req.content)
            self.assertIn("systemInstruction", body)
            self.assertEqual(body["generationConfig"]["thinkingConfig"]["thinkingLevel"], "LOW")
            self.assertIn("Plan Paris", body["contents"][0]["parts"][0]["text"])
            return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
                "parts": [{"thought": True, "text": "private"}, {"text": "Walk"}, {"text": " downtown"}]
            }}]})

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as transport:
                client = get_llm(agent="itinerary", http_async_client=transport)
                result = await generate_single_day(client, 1, 1, "Plan Paris", "", "", "")
                self.assertEqual(result["content"], "Walk downtown")

        with use_credentials(Credentials(groq_api_key="session")), patch("src.clients.llm._build_llm") as groq:
            asyncio.run(run())
            groq.assert_not_called()
            get_llm()
            self.assertEqual(groq.call_args.args[1], "session")

    @patch.object(settings, "GEMINI_ITINERARY_API_KEY", "gemini-test")
    def test_gemini_rate_limit_and_incomplete_response(self):
        from src.clients.gemini import GeminiItinerary
        response = httpx.Response(429, json={"error": {"details": [{"retryDelay": "3.5s"}]}})
        self.assertEqual(GeminiItinerary._retry_delay(response, 1), 3.5)
        request = AsyncMock(side_effect=[
            httpx.Response(429, headers={"Retry-After": "1"}),
            httpx.Response(200, json={"candidates": [{"finishReason": "MAX_TOKENS"}]}),
        ])

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as transport:
                client = get_llm(agent="itinerary", http_async_client=transport)
                result = await generate_single_day(client, 1, 1, "Plan Paris", "", "", "")
                self.assertFalse(result["success"])
                self.assertEqual(request.await_count, 2)
        asyncio.run(run())

    def test_real_client_with_mock_transport(self):
        sends = []

        async def request(req):
            sends.append(asyncio.get_running_loop().time())
            self.assertEqual(req.extensions["timeout"]["read"], 15)
            self.assertEqual(req.headers["authorization"], "Bearer dedicated")
            if len(sends) == 1:
                return httpx.Response(429, headers={"Retry-After": "0.1"},
                                      json={"error": {"message": "Rate limited"}})
            return httpx.Response(200, json={
                "id": "completion", "model": "test", "created": 1, "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "Morning walk"}}],
            })

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(request)) as transport:
                model = get_llm(agent="itinerary", http_async_client=transport)
                # Force the SDK to retry immediately. The transport must still wait.
                with patch("groq.AsyncGroq._calculate_retry_timeout", return_value=0):
                    result = await model.ainvoke("Plan a day")
                self.assertEqual(len(sends), 2)
                self.assertGreaterEqual(sends[1] - sends[0], 0.1)
                self.assertEqual(result.content, "Morning walk")
        asyncio.run(run())

    def test_throttled_workers_observe_longest_deadline_and_resume_separately(self):
        async def run():
            limiter = GroqItineraryLimiter()
            now = 0
            sends = []
            request = httpx.Request("POST", "https://example.test")

            async def sleep(seconds):
                nonlocal now
                now += seconds
                if now == 3:
                    await limiter.after_response(httpx.Response(429, headers={"retry-after": "2.5"}))
                await original_sleep(0)

            async def send():
                await limiter.before_request(request)
                sends.append(now)

            original_sleep = asyncio.sleep
            with patch("src.clients.groq_limits.monotonic", side_effect=lambda: now), \
                    patch("src.clients.groq_limits.asyncio.sleep", sleep):
                await limiter.after_response(httpx.Response(429, headers={"retry-after": "3"}))
                await limiter.after_response(httpx.Response(429, headers={"retry-after": "1"}))
                await asyncio.gather(send(), send(), send())
                self.assertEqual(sends, [5.5, 6.5, 7.5])
        asyncio.run(run())

    def test_exhausted_quota_and_retry_after(self):
        async def run():
            for headers, status, expected in [
                ({"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "2s500ms"}, 200, 2.5),
                ({"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "1m10s"}, 200, 70),
                ({"retry-after": "4", "x-ratelimit-remaining-tokens": "0",
                  "x-ratelimit-reset-tokens": "45s"}, 429, 4),
                ({"retry-after": "bad"}, 429, 2),
            ]:
                limiter = GroqItineraryLimiter()
                with patch("src.clients.groq_limits.monotonic", return_value=10):
                    await limiter.after_response(httpx.Response(status, headers=headers))
                    self.assertEqual(limiter._next, 10 + expected)
        asyncio.run(run())

    def test_long_groq_wait_stops_sdk_workers_and_last_pass(self):
        async def run():
            from src.agents.itinerary_agent import _generate
            started = 0
            ready = asyncio.Event()

            async def respond(request):
                nonlocal started
                started += 1
                if started == 5:
                    ready.set()
                await ready.wait()
                return httpx.Response(429, headers={"Retry-After": "864", "x-ratelimit-remaining-requests": "0"},
                                      json={"error": {"message": "Rate limit reached"}})

            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as transport:
                client = get_llm(agent="itinerary", http_async_client=transport)
                state = dict(self.plan, duration_days=7)
                async with asyncio.timeout(3):
                    result = await _generate(state, client)
                self.assertEqual(started, 5)
                self.assertEqual(result["llm_calls"], 5)
                self.assertIn("15 minutes", result["itinerary_warning"])
                self.assertEqual(result["itinerary"], "")
        asyncio.run(run())

    def test_last_available_request_keeps_completed_day(self):
        limiter = GroqItineraryLimiter()

        async def answer(messages):
            await limiter.after_response(httpx.Response(200, headers={
                "x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "14m24s"}))
            return SimpleNamespace(content="Morning walk")

        client = SimpleNamespace(ainvoke=answer, limiter=limiter)
        with patch("src.agents.itinerary_agent.get_llm", return_value=client):
            result = itinerary_agent(dict(self.plan, duration_days=3))
        self.assertEqual(result["llm_calls"], 1)
        self.assertIn("Morning walk", result["itinerary"])
        self.assertIn("## Day 3", result["itinerary"])
        self.assertNotIn("Planning in progress", result["itinerary"])
        self.assertIn("quota", result["itinerary_warning"])

    def test_short_prompt_preserves_preferences_and_omits_missing_context(self):
        self.plan.update(user_query="Keep mornings free and avoid dairy", destination="Paris",
                         weather_results="Rain after lunch")
        self.simulate([SimpleNamespace(content="Museum")])
        prompt = self.invoke.await_args.args[0][-1].content
        self.assertEqual(prompt.count(self.plan["user_query"]), 1)
        self.assertIn("Destination: Paris", prompt)
        self.assertIn("Weather: Rain after lunch", prompt)
        for empty in ("Flights:", "Hotels:", "None", "Unavailable"):
            self.assertNotIn(empty, prompt)

    def test_retry_diagnostic_identifies_day_without_response_body(self):
        async def reply(messages):
            await _log_response(httpx.Response(429, text="private response"))
            return SimpleNamespace(content="Walk")

        with self.assertLogs("src.agents.itinerary_agent", level="INFO") as logs:
            asyncio.run(generate_single_day(SimpleNamespace(ainvoke=reply), 7, 7, "", "", "", "", attempt=2))
        output = "\n".join(logs.output)
        self.assertIn("day=7/7 attempt=2 http_status=429", output)
        self.assertNotIn("private response", output)

    def test_summary_single_attempt(self):
        model = get_llm(agent="summary")
        self.assertEqual(model.request_timeout, 10)
        self.assertEqual(model.max_retries, 0)

    def simulate(self, effect):
        self.invoke = AsyncMock(side_effect=effect)
        client = RateLimitedChatGroq(SimpleNamespace(ainvoke=self.invoke))
        with patch("src.agents.itinerary_agent.get_llm", return_value=client) as factory:
            result = itinerary_agent(self.plan)
        factory.assert_called_once()
        self.assertEqual(factory.call_args.kwargs["agent"], "itinerary")
        return result

    def test_five_async_workers_and_ordered_results(self):
        self.plan["duration_days"] = 8
        active = peak = 0

        async def answer(messages):
            nonlocal active, peak
            active += 1
            peak = max(active, peak)
            await asyncio.sleep(0)
            active -= 1
            return SimpleNamespace(content="Walk")

        result = self.simulate(answer)
        self.assertEqual(peak, 5)
        self.assertEqual(result["llm_calls"], 8)
        self.assertEqual([line for line in result["itinerary"].splitlines() if line.startswith("## ")],
                         [f"## Day {day}" for day in range(1, 9)])

    def test_stalled_day_is_cancelled_and_retried_alone(self):
        self.plan["duration_days"] = 2
        cancelled = []

        async def answer(messages):
            if self.invoke.await_count == 1:
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.append(True)
            return SimpleNamespace(content="Museum")

        with patch("src.agents.itinerary_agent.DAY_TIMEOUT_SECONDS", 0.02), \
                self.assertLogs("src.agents.itinerary_agent", level="INFO") as logs:
            result = self.simulate(answer)
        self.assertEqual(cancelled, [True])
        self.assertEqual(self.invoke.await_count, 3)
        self.assertEqual(result["itinerary"].count("Museum"), 2)
        output = "\n".join(logs.output)
        self.assertIn("day=1/2 attempt=1 status=timeout elapsed=", output)
        self.assertIn("day=2/2 attempt=1 status=completed", output)
        self.assertIn("day=1/2 attempt=2 status=completed", output)
        self.assertNotIn("Plan Paris", output)

    def test_repeated_timeout_keeps_placeholder(self):
        async def stall(messages):
            await asyncio.Event().wait()

        with patch("src.agents.itinerary_agent.DAY_TIMEOUT_SECONDS", 0.01):
            result = self.simulate(stall)
        self.assertEqual(self.invoke.await_count, 2)
        self.assertIn("Day 1: Planning in progress...", result["itinerary"])

    def test_rate_limit_layers_and_last_pass(self):
        response = httpx.Response(429, request=httpx.Request("POST", "https://example.test"))
        error = APIStatusError("429 try again in 2s", response=response, body=None)
        with patch("asyncio.sleep", new_callable=AsyncMock) as sleep:
            result = self.simulate([error] * 6 + [SimpleNamespace(content="Museum")])
        self.assertEqual(self.invoke.await_count, 7)
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [3.] * 5)
        self.assertEqual(result["llm_calls"], 2)
        self.assertIn("Museum", result["itinerary"])

    def test_original_failed_day_placeholder(self):
        self.plan["duration_days"] = 2
        result = self.simulate([SimpleNamespace(content="Museum"), RuntimeError(), RuntimeError()])
        self.assertEqual(result["llm_calls"], 3)
        self.assertIn("## Day 1\n\nMuseum", result["itinerary"])
        self.assertIn("## Day 2\n\nDay 2: Planning in progress...", result["itinerary"])
        self.assertNotIn("itinerary_warning", result)

    def test_failed_edit_keeps_previous_day(self):
        self.plan.update(itinerary_mode="edit", target_day=1, itinerary="## Day 1\n\nOld")
        result = self.simulate(RuntimeError("offline"))
        self.assertNotIn("itinerary", result)
        self.assertIn("unchanged", result["itinerary_warning"])
        self.assertEqual(self.invoke.await_count, 1)
