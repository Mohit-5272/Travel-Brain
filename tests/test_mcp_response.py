import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.messages import ToolMessage
from langchain_core.tools import ToolException

from src.mcp_servers.flights import FlightSearchError, decode_result
from src.mcp_servers.remote import _serpapi_search
from src.mcp_servers.response import normalize_response
from src.mcp_servers.serpapi import decode_payload


def adapter_result(content="", structured=None, status="success"):
    return normalize_response(ToolMessage(
        tool_call_id="test",
        content=content,
        artifact={"structured_content": structured},
        status=status,
    ))


def sdk_result(text="", structured=None, error=False):
    return SimpleNamespace(
        isError=error,
        structuredContent=structured,
        content=[SimpleNamespace(text=text)] if text else [],
    )


class ToolResponses(unittest.TestCase):
    def test_text_blocks_json_and_plain_text(self):
        blocks = [
            {"type": "image", "url": "unused"},
            {"type": "text", "text": '{"city":'},
            {"type": "text", "text": '"Tokyo"}'},
        ]
        self.assertEqual(adapter_result(blocks).value, {"city": "Tokyo"})
        self.assertEqual(adapter_result("[1, 2]").value, [1, 2])
        self.assertEqual(adapter_result("clear skies").value, "clear skies")
        self.assertEqual(adapter_result([]).value, "")

    def test_empty_structured_object_is_distinct_from_missing_data(self):
        self.assertEqual(adapter_result("display only", {}).value, {})
        self.assertEqual(adapter_result("fallback", None).value, "fallback")

    def test_serpapi_envelopes_match_sdk(self):
        for key in ("best_flights", "properties", "organic_results"):
            payload = {key: [{"name": "example"}]}
            encoded = json.dumps(payload)
            for text, structured in (
                ("ignored", payload),
                ("ignored", {"result": payload}),
                ("ignored", {"result": encoded}),
                (encoded, None),
                (encoded, {"result": ""}),
            ):
                with self.subTest(key=key, structured=structured):
                    old = sdk_result(text, structured)
                    new = adapter_result([{"type": "text", "text": text}], structured)
                    self.assertEqual(decode_payload(new), payload)
                    self.assertEqual(decode_payload(new), decode_payload(old))

    def test_empty_malformed_and_non_object_results_match_sdk(self):
        for text in ("", "{broken", "[]", "null"):
            with self.subTest(text=text):
                old, new = sdk_result(text), adapter_result(text)
                if text in ("", "{broken"):
                    for result in (old, new):
                        with self.assertRaises(ValueError):
                            decode_payload(result)
                with self.assertRaises(FlightSearchError) as before:
                    decode_result(old)
                with self.assertRaises(FlightSearchError) as after:
                    decode_result(new)
                self.assertEqual(after.exception.reason, before.exception.reason)

    def test_error_status_overrides_success_artifact_and_keeps_safe_categories(self):
        for detail, reason in (("quota reached", "provider_quota"), ("invalid api key", "provider_auth")):
            text = detail + " SECRET"
            for result in (
                sdk_result(text, error=True),
                adapter_result(text, {"best_flights": [{"booking_token": "SECRET"}]}, "error"),
                adapter_result(structured={"result": json.dumps({"error": text})}),
                normalize_response(ToolException(text)),
            ):
                with self.assertRaises(FlightSearchError) as caught:
                    decode_result(result)
                self.assertEqual(caught.exception.reason, reason)
                self.assertNotIn("SECRET", str(caught.exception))

    def test_failed_message_cannot_supply_success_data(self):
        result = adapter_result('{"booking_token":"SECRET"}', {"price": 1}, "error")
        self.assertTrue(result.isError)
        self.assertIsNone(result.value)
        self.assertNotIn("SECRET", repr(result))
        with self.assertRaises(FlightSearchError):
            decode_result(result)
        with patch("src.mcp_servers.serpapi.invoke_session_tool", return_value=result), \
                self.assertRaisesRegex(ValueError, "^SerpApi search failed$"):
            asyncio.run(_serpapi_search({"engine": "google_hotels"}))
