"""
Remote MCP servers, reached over HTTP.

Google Hotels and visa searches through SerpApi, plus Tavily web search.
"""

import asyncio
import json

from src.clients.cache import async_cached
from src.config.settings import CACHE_TTL_HOTELS, SERPAPI_API_KEY
from src.mcp_servers.config import get_client, load_tools, require_tools
from src.utils.hotel_rates import google_hotel_records

SERVER_NAME = "tavily"
SEARCH_TOOL_NAME = "tavily_search"


_search_tool = None


async def _serpapi_search(params: dict) -> dict:
    async with asyncio.timeout(45), get_client().session("serpapi") as session:
        response = await session.call_tool("search", {"params": params, "mode": "complete"})
    if response.isError:
        raise ValueError("SerpApi search failed")
    payload = response.structuredContent or {}
    payload = payload.get("result", payload) or (response.content[0].text if response.content else "")
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, dict) or "error" in payload:
        raise ValueError("SerpApi search unavailable")
    return payload


@async_cached(prefix="serpapi:visa", ttl=6 * 3600)
async def google_visa_search(query: str) -> list[str]:
    """Keep only organic snippets and their source URLs for the visa prompt."""
    if not SERPAPI_API_KEY:
        raise ValueError("Missing SerpApi key")
    payload = await _serpapi_search({"engine": "google", "q": query, "hl": "en"})
    snippets = []
    for result in payload.get("organic_results") or []:
        if not isinstance(result, dict):
            continue
        link, snippet = result.get("link"), result.get("snippet")
        if not isinstance(link, str) or not link.startswith(("https://", "http://")):
            continue
        if isinstance(snippet, str) and snippet.strip():
            snippets.append(f"Source: {link}\n{snippet.strip()[:600]}")
        if len(snippets) == 5:
            break
    if not snippets:
        raise ValueError("No usable visa search results")
    return snippets


@async_cached(prefix="serpapi:hotels", ttl=CACHE_TTL_HOTELS)
async def google_hotels_search(params: dict):
    """Cache normalized properties only, keyed by the full search parameters."""
    payload = await _serpapi_search(params)
    records = google_hotel_records(payload, params)
    if not records:
        raise ValueError("No matching Google Hotels results")
    return records


async def _get_search_tool():
    """Connect to Tavily once and keep the search tool handle."""

    global _search_tool

    if _search_tool is not None:
        return _search_tool

    tools = await load_tools(SERVER_NAME)
    require_tools(SERVER_NAME, tools, SEARCH_TOOL_NAME)

    _search_tool = tools[SEARCH_TOOL_NAME]

    return _search_tool


@async_cached(prefix="tavily:search", ttl=CACHE_TTL_HOTELS)
async def tavily_mcp_search(query: str):
    """Search the web. Cached, because the same trip is asked about often."""

    tool = await _get_search_tool()

    return await tool.ainvoke({"query": query})
