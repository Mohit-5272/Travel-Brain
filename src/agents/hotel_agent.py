"""Use Google Hotels for dated stays and Tavily extraction as a fallback."""

import json
import logging
from typing import Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.output_parsers import JsonOutputParser
from pydantic import BaseModel, Field

from src.agents.prompts import HOTEL_SEARCH_QUERY
from src.clients.llm import get_llm
from src.graph.state import TravelState
from src.config import settings
from src.mcp_servers.remote import google_hotels_search, tavily_mcp_search
from src.utils.async_utils import bump_llm_calls, run_async, unwrap
from src.utils.hotel_rates import hotel_search_params, nightly_usd, snippet_rate
from src.utils.budget_input import research_constraints

log = logging.getLogger(__name__)


# ── Pydantic schema ───────────────────────────────────────────────────────────
# final_agent.py reads `price_per_night_usd` from each item — keep this field.

class HotelItem(BaseModel):
    name: str = Field(description="Full name of the hotel or accommodation")
    city: str = Field(description="City or area where the hotel is located")
    price_per_night_usd: Optional[float] = Field(
        default=None,
        description="Estimated price per night in USD (null if not found)"
    )
    rating: Optional[float] = Field(
        default=None,
        description="Star or review rating out of 5 (null if not found)"
    )
    summary: str = Field(
        description=(
            "1-2 sentence description: why this hotel is a good choice, "
            "key amenities, and location highlights. Plain English only."
        )
    )
    url: str = Field(description="Direct booking or hotel detail URL")


class HotelList(BaseModel):
    hotels: list[HotelItem]


# ── LLM-based structured extraction ──────────────────────────────────────────

HOTEL_EXTRACTION_SYSTEM = """You are a hotel search specialist.

Your task: given raw search result snippets, extract 3–5 REAL individual hotels.

STRICT RULES:
- Only include genuine hotels, hostels, resorts or serviced apartments.
- DISCARD: tour packages, day-trip products, travel agencies, review-aggregator list pages (e.g. TripAdvisor top-10 articles), and any item that bundles multiple hotels.
- DISCARD: navigation crumbs, button labels, and website UI text (words like "Bestseller", "New", "Pre-BookOnly", "Comingsoon", "Optional Excursions").
- Use only explicitly USD nightly prices from search results. Never convert foreign prices or use a budget as a price.
- If a price mentions "per person" for a multi-day package, it is NOT a nightly rate — set price_per_night_usd to null.
- Write summary in clean, plain English. No markdown symbols, no slashes, no raw HTML.
- If fewer than 3 real hotels are identifiable, return however many you can find (even 1 is fine).
"""


def extract_hotels_with_llm(raw_search_results: dict, user_query: str) -> list[dict]:
    """
    Pass Tavily search results through an LLM + JsonOutputParser pipeline
    to get a clean, validated list of hotel dicts.

    Returns a list of dicts matching the HotelItem schema.
    Raises an exception if the LLM call or parsing fails (caller handles fallback).
    """
    # Serialise only the top-5 results to keep the prompt short
    snippets = []
    for item in raw_search_results.get("results", [])[:6]:
        url     = item.get("url", "")
        title   = item.get("title", "")
        content = item.get("content", "")[:600]
        snippets.append(f"URL: {url}\nTitle: {title}\nContent: {content}")

    search_text = "\n\n---\n\n".join(snippets)

    parser = JsonOutputParser(pydantic_object=HotelList)

    prompt = (
        f"User travel request: {user_query}\n\n"
        f"Raw search results:\n{search_text}\n\n"
        f"Extract hotels following the schema below. "
        f"Return ONLY valid JSON — no prose, no markdown fences.\n\n"
        f"{parser.get_format_instructions()}"
    )

    response = get_llm().invoke([
        SystemMessage(content=HOTEL_EXTRACTION_SYSTEM),
        HumanMessage(content=prompt),
    ])

    parsed = parser.parse(response.content)

    # JsonOutputParser with HotelList returns {"hotels": [...]}
    hotel_list = parsed.get("hotels", parsed) if isinstance(parsed, dict) else parsed

    # Normalise to plain dicts (Pydantic models → dict if needed)
    result = []
    for h in hotel_list:
        if hasattr(h, "model_dump"):
            result.append(h.model_dump())
        elif isinstance(h, dict):
            result.append(h)
    return result


# ── Legacy fallback (unchanged from original) ─────────────────────────────────

def _legacy_extract(search_results: dict) -> list[dict]:
    """
    Original regex-based extraction used as a fallback if the LLM call fails.
    Preserved exactly to avoid any regression.
    """
    if not isinstance(search_results, dict) or "results" not in search_results:
        return []

    excluded_domains = ["youtube.com", "facebook.com", "instagram.com"]
    formatted = []

    for item in search_results.get("results", []):
        url = item.get("url", "")
        if any(domain in url.lower() for domain in excluded_domains):
            continue

        title   = item.get("title", "Hotel Option")
        content = item.get("content", "")
        if len(content) > 300:
            content = content[:297] + "..."

        formatted.append({
            "name":               title,
            "city":               "",
            "price_per_night_usd": snippet_rate(content),
            "rating":             None,
            "summary":            content,
            "url":                url,
        })

        if len(formatted) >= 5:
            break

    return formatted


# ── Agent entry point ─────────────────────────────────────────────────────────

def hotel_agent(state: TravelState):
    user_query = state["user_query"]
    params = hotel_search_params(state)
    if params and settings.SERPAPI_API_KEY:
        try:
            hotels = run_async(google_hotels_search(params))
            if hotels:
                return {
                    "hotel_results": json.dumps(hotels),
                    "messages": [AIMessage(content="Hotel information fetched.")],
                    "llm_calls": 0,
                }
        except Exception as exc:
            log.warning("Google Hotels unavailable (%s), using Tavily", type(exc).__name__)

    # Problem 3 fix: anchor the Tavily search with the persistent destination so
    # vague follow-ups like "find cheaper stays" don't lose the city name.
    dest = state.get("destination", "") or ""
    if dest and dest.lower() not in user_query.lower():
        anchored_query = f"{user_query} in {dest}"
    else:
        anchored_query = user_query

    query = HOTEL_SEARCH_QUERY.format(user_query=anchored_query)

    # 1. Fetch raw results from Tavily MCP
    try:
        hotel_results_raw = run_async(tavily_mcp_search(query))
    except Exception as exc:
        log.warning("Hotel lookup failed (%s)", type(exc).__name__)
        return {"hotel_results": "Hotel information unavailable."}
    hotel_results     = unwrap(hotel_results_raw)

    # 2. Try LLM-based structured extraction first
    llm_used = 0
    try:
        formatted_hotels = extract_hotels_with_llm(hotel_results, anchored_query + "\nConstraints: " + research_constraints(state))
        llm_used = 1
        log.info("hotel_agent: LLM extraction returned %d hotels", len(formatted_hotels))
    except Exception as exc:
        log.warning("hotel_agent: LLM extraction failed (%s), falling back to regex", exc)
        formatted_hotels = _legacy_extract(hotel_results)

    for hotel in formatted_hotels:
        hotel["provider"] = "Tavily"
        hotel["price_per_night_usd"] = nightly_usd(hotel.get("price_per_night_usd"))

    return {
        "hotel_results": json.dumps(formatted_hotels),
        "messages":      [AIMessage(content="Hotel information fetched.")],
        "llm_calls":     bump_llm_calls(state, llm_used),
    }
