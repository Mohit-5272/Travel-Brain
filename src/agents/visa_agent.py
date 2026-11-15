"""Researches visa and entry requirements for the destination country.

Uses Tavily MCP search (same as hotel_agent) + one structured LLM call.
Runs in parallel with flight, hotel, and weather agents — adds zero latency.

Output is a structured markdown string with sections:
  VISA STATUS / DURATION / PASSPORT VALIDITY / FEE / PROCESSING TIME /
  OFFICIAL URL / KEY NOTES
"""

import logging
import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.clients.llm import get_llm
from src.graph.state import TravelState
from src.mcp_servers.remote import tavily_mcp_search
from src.utils.async_utils import bump_llm_calls, run_async, unwrap

log = logging.getLogger(__name__)

VISA_SYSTEM_PROMPT = """You are a travel visa expert.
Given search results about visa requirements, extract and structure the following:

1. VISA STATUS: One of: "Visa Free", "e-Visa Available", "Visa on Arrival", "Embassy Visa Required"
2. DURATION: How many days are allowed (e.g. "90 days")
3. PASSPORT VALIDITY: Minimum passport validity required (e.g. "6 months beyond travel date")
4. FEE: Visa fee if applicable (e.g. "$25 USD") or "Free" if visa-free
5. PROCESSING TIME: For e-Visa or embassy visa (e.g. "3-5 business days") or "Not required" if visa-free
6. OFFICIAL URL: The official government or embassy URL for applications (if available)
7. KEY NOTES: Any important conditions (return ticket required, proof of funds, etc.)

Format your response as clean, readable markdown with these exact section headers.
If information is not available in the search results, write "Not specified".
Keep it concise and accurate. Do not guess — only state what the search results confirm.
"""


def _extract_origin(user_query: str) -> str:
    """Extract the origin city/country from 'from <Place>' pattern."""
    m = re.search(r'\bfrom\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', user_query)
    return m.group(1) if m else "United States"


def _extract_destination(user_query: str) -> str:
    """Extract the destination city/country. Tries multiple patterns in order."""
    # 1. "to <City>"
    m = re.search(r'\bto\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', user_query)
    if m:
        return m.group(1)
    # 2. "<City> trip"
    m = re.search(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+trip\b', user_query)
    if m:
        return m.group(1)
    # 3. "in <City>"
    m = re.search(r'\bin\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', user_query)
    if m:
        return m.group(1)
    # 4. First capitalised word group as a last resort
    words = re.findall(r'[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?', user_query)
    return words[0] if words else "the destination"


def visa_agent(state: TravelState) -> dict:
    user_query  = state["user_query"]
    # Problem 3 fix: use persistent state["destination"] and state["origin"] before
    # falling back to regex extraction on the (possibly vague) user_query.
    origin      = state.get("origin", "") or _extract_origin(user_query)
    destination = state.get("destination", "") or _extract_destination(user_query)

    log.info("visa_agent: checking requirements for %s → %s", origin, destination)

    search_query = (
        f"visa entry requirements for {origin} citizens visiting {destination} "
        f"2025 2026 official government embassy e-visa on arrival"
    )

    try:
        raw_results = run_async(tavily_mcp_search(search_query))
        search_data = unwrap(raw_results)

        # Extract text snippets from Tavily results (up to 5 sources)
        snippets = []
        if isinstance(search_data, dict) and "results" in search_data:
            for item in search_data["results"][:5]:
                content = item.get("content", "")
                url     = item.get("url", "")
                if content:
                    snippets.append(f"Source: {url}\n{content[:600]}")

        search_text = "\n\n---\n\n".join(snippets) if snippets else "No search results found."

        prompt = (
            f"Origin country / passport: {origin}\n"
            f"Destination: {destination}\n\n"
            f"Search results:\n{search_text}\n\n"
            f"Provide structured visa requirements based on the above."
        )

        response = get_llm().invoke([
            SystemMessage(content=VISA_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])

        visa_results = response.content

    except Exception as exc:
        log.error("visa_agent failed: %s", exc)
        visa_results = (
            f"## Visa Requirements\n\n"
            f"Could not automatically retrieve visa requirements for "
            f"{origin} citizens visiting {destination}.\n\n"
            f"**Recommended:** Check the official embassy website or "
            f"[IATA Travel Centre](https://www.iata.org/en/services/compliance-hub/travel-centre/) "
            f"for the most accurate and up-to-date information."
        )

    return {
        "visa_results": visa_results,
        "messages":     [AIMessage(content="Visa requirements fetched.")],
        "llm_calls":    bump_llm_calls(state, 1),
    }

