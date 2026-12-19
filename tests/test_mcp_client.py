import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch

from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool, ToolException

from src.clients.cache import build_key
from src.mcp_servers.client import invoke_session_tool
from src.mcp_servers.config import load_tools
from src.mcp_servers.remote import google_visa_search


class SessionTools(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        client = self.enterContext(patch("src.mcp_servers.client.get_client")).return_value
        self.session = client.session
        self.context = self.session.return_value
        self.tool = SimpleNamespace(name="search", ainvoke=AsyncMock(return_value="ok"))
        self.discover = self.enterContext(
            patch("src.mcp_servers.client.load_mcp_tools", return_value=[self.tool])
        )

    async def test_only_requested_server_is_open_during_invocation(self):
        async def search(arguments):
            self.context.__aexit__.assert_not_awaited()
            return "result"

        self.tool.ainvoke.side_effect = search
        result = await invoke_session_tool("serpapi", "search", {"q": "Tokyo"})
        self.assertEqual(result, "result")
        self.session.assert_called_once_with("serpapi")
        self.discover.assert_awaited_once_with(self.context.__aenter__.return_value)
        self.tool.ainvoke.assert_awaited_once_with({"q": "Tokyo"})
        self.context.__aexit__.assert_awaited_once()

    async def test_unavailable_server_does_not_block_another_server(self):
        self.session.side_effect = [ConnectionError("offline"), self.context]
        with self.assertRaises(ConnectionError):
            await invoke_session_tool("offline", "search", {})
        self.assertEqual(await invoke_session_tool("serpapi", "search", {}), "ok")
        self.assertEqual(self.session.call_args_list, [call("offline"), call("serpapi")])

    async def test_structured_calls_keep_artifacts_and_use_distinct_ids(self):
        async def search(q: str):
            return "display only", {"structured_content": {"city": q}}

        tool = StructuredTool.from_function(
            coroutine=search, description="Test search", response_format="content_and_artifact"
        )
        self.tool.ainvoke.side_effect = tool.ainvoke
        for city in ("Tokyo", "Delhi"):
            result = await invoke_session_tool("serpapi", "search", {"q": city}, structured=True)
            self.assertEqual(result.value, {"city": city})
        calls = [args.args[0] for args in self.tool.ainvoke.await_args_list]
        self.assertEqual(len({item["id"] for item in calls}), 2)
        self.assertTrue(all(item["name"] == "search" for item in calls))

    async def test_only_tool_exceptions_become_error_responses(self):
        self.tool.ainvoke.side_effect = [ToolException("quota reached"), TimeoutError()]
        result = await invoke_session_tool("serpapi", "search", {}, structured=True)
        self.assertTrue(result.isError)
        self.assertIsNone(result.value)
        with self.assertRaises(TimeoutError):
            await invoke_session_tool("serpapi", "search", {}, structured=True)
        self.assertEqual(self.context.__aexit__.await_count, 2)

    async def test_visa_cache_hit_skips_session_and_search(self):
        self.tool.ainvoke.return_value = ToolMessage(
            tool_call_id="test",
            content='{"organic_results":[{"link":"https://example.org","snippet":"Visa rules"}]}',
        )
        query = "India visiting Japan"
        with patch("src.mcp_servers.remote.SERPAPI_API_KEY", "test"), \
                patch("src.clients.cache.get_client") as cache:
            cache.return_value.get.return_value = None
            first = await google_visa_search(query)
            self.assertEqual(first, ["Source: https://example.org\nVisa rules"])
            key, ttl, cached = cache.return_value.setex.call_args.args
            self.assertEqual((key, ttl), (build_key("serpapi:visa", (query,), {}), 6 * 3600))
            cache.return_value.get.return_value = cached
            self.assertEqual(await google_visa_search(query), first)
        self.session.assert_called_once_with("serpapi")
        self.tool.ainvoke.assert_awaited_once()
        envelope = self.tool.ainvoke.await_args.args[0]
        self.assertEqual(envelope["name"], "search")
        self.assertEqual(envelope["args"], {
            "params": {"engine": "google", "q": query, "hl": "en"}, "mode": "complete",
        })

    async def test_missing_tool_reports_available_names_and_closes(self):
        with self.assertRaisesRegex(RuntimeError, "serpapi.*missing.*Available tools: search"):
            await invoke_session_tool("serpapi", "missing", {})
        self.tool.ainvoke.assert_not_awaited()
        self.context.__aexit__.assert_awaited_once()

    async def test_cancellation_closes_session_during_invocation(self):
        started = asyncio.Event()

        async def search(arguments):
            started.set()
            await asyncio.Future()

        self.tool.ainvoke.side_effect = search
        task = asyncio.create_task(invoke_session_tool("serpapi", "search", {}))
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.context.__aexit__.assert_awaited_once()

    async def test_timeout_closes_session_during_discovery(self):
        async def discover(session):
            await asyncio.Future()

        self.discover.side_effect = discover
        with self.assertRaises(TimeoutError):
            async with asyncio.timeout(0):
                await invoke_session_tool("serpapi", "search", {})
        self.discover.assert_awaited_once()
        self.context.__aexit__.assert_awaited_once()
        self.tool.ainvoke.assert_not_awaited()


class ToolDiscovery(unittest.TestCase):
    def test_session_tools_are_discovered_again_on_a_new_event_loop(self):
        contexts = [MagicMock(), MagicMock()]
        tools = [SimpleNamespace(name="search", ainvoke=AsyncMock(return_value=i)) for i in range(2)]
        with patch("src.mcp_servers.client.get_client") as client, patch(
            "src.mcp_servers.client.load_mcp_tools", side_effect=[[tool] for tool in tools]
        ) as discover:
            client.return_value.session.side_effect = contexts
            for i, context in enumerate(contexts):
                self.assertEqual(asyncio.run(invoke_session_tool("serpapi", "search", {})), i)
                context.__aexit__.assert_awaited_once()
            self.assertEqual(discover.await_args_list, [call(c.__aenter__.return_value) for c in contexts])

    def test_stateless_discovery_is_scoped_to_one_server(self):
        tool = SimpleNamespace(name="get_forecast")
        with patch("src.mcp_servers.config.get_client") as client:
            get_tools = AsyncMock(return_value=[tool])
            client.return_value.get_tools = get_tools
            self.assertEqual(asyncio.run(load_tools("weather")), {"get_forecast": tool})
            get_tools.assert_awaited_once_with(server_name="weather")
