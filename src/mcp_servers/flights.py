"""Google Flights via SerpApi MCP. Only normalized fields leave the flight agent."""
import json
from contextlib import asynccontextmanager

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from src.mcp_servers.config import REMOTE_SERVERS


class FlightSearchError(Exception):
    """Safe message for display. Never include raw responses or request tokens."""


def decode_result(result):
    payload = result.structuredContent or {}
    payload = payload.get("result", payload) or (result.content[0].text if result.content else "")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            payload = {"error": payload}
    if not isinstance(payload, dict):
        raise FlightSearchError("Unexpected response from Google Flights.")
    if result.isError or "error" in payload:
        error = str(payload.get("error", "")).lower()
        if any(word in error for word in ("quota", "run out", "limit", "429", "credits")):
            raise FlightSearchError("SerpApi search limit reached. Please try again later.")
        if any(word in error for word in ("api key", "unauthorized", "401", "403")):
            raise FlightSearchError("SerpApi authentication failed. Check the server key.")
        raise FlightSearchError("Google Flights could not complete this search. Check the route and dates.")
    return payload


@asynccontextmanager
async def flight_search():
    config = REMOTE_SERVERS["serpapi"]
    async with streamablehttp_client(config["url"], headers=config["headers"]) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()

            async def search(params):
                response = await session.call_tool("search", {"params": params, "mode": "complete"})
                return decode_result(response)

            yield search
