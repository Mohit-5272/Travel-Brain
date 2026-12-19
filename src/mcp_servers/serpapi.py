"""Invoke SerpApi and decode its envelope before provider-specific validation."""

import json

from src.mcp_servers.client import invoke_session_tool
from src.mcp_servers.response import ToolResponse


async def invoke_search(params: dict) -> ToolResponse:
    return await invoke_session_tool(
        "serpapi", "search", {"params": params, "mode": "complete"}, structured=True
    )


def decode_payload(result, *, plain_text_error=False):
    payload = result.structuredContent or {}
    payload = payload.get("result", payload)
    if not payload:
        if isinstance(result, ToolResponse):
            payload = result.text
        else:
            payload = result.content[0].text if result.content else ""
    if not isinstance(payload, str):
        return payload
    try:
        return json.loads(payload)
    except ValueError:
        if plain_text_error:
            return {"error": payload}
        raise
