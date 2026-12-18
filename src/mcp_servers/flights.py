"""Google Flights via SerpApi MCP. Only normalized fields leave the flight agent."""
from contextlib import asynccontextmanager

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from src.mcp_servers.config import REMOTE_SERVERS
from src.mcp_servers.serpapi import decode_payload


class FlightSearchError(Exception):
    """Safe message for display. Never include raw responses or request tokens."""

    def __init__(self, message, reason="unknown"):
        super().__init__(message)
        self.reason = reason


def provider_reason(error):
    """Classify provider text without logging the text, URLs or request tokens."""
    for field in ("departure_id", "arrival_id", "outbound_date", "return_date",
                  "travel_class", "adults", "currency"):
        if field in error:
            return "provider_" + field
    for reason, phrases in (
        ("no_results", ("no results", "no flights", "hasn't returned", "did not return")),
        ("date", ("date", "past", "too far in advance")),
        ("route", ("airport", "route", "departure", "arrival")),
        ("parameters", ("parameter", "invalid argument", "validation error")),
        ("timeout", ("timeout", "timed out")),
        ("unavailable", ("unavailable", "internal error", "temporarily", "503")),
    ):
        if any(phrase in error for phrase in phrases):
            return "provider_" + reason
    return "provider_unclassified"


def decode_result(result):
    payload = decode_payload(result, plain_text_error=True)
    if not isinstance(payload, dict):
        raise FlightSearchError("Unexpected response from Google Flights.", "provider_format")
    if result.isError or "error" in payload:
        error = str(payload.get("error", "")).lower()
        if any(word in error for word in ("quota", "run out", "limit", "429", "credits")):
            raise FlightSearchError("SerpApi search limit reached. Please try again later.", "provider_quota")
        if any(word in error for word in ("api key", "unauthorized", "401", "403")):
            raise FlightSearchError("SerpApi authentication failed. Check the server key.", "provider_auth")
        raise FlightSearchError("Google Flights could not complete this search. Check the route and dates.",
                                provider_reason(error))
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
