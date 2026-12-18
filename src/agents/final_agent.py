"""Assembles the user-facing answer from the other agents' results.

PERFORMANCE NOTE: The previous version made 4 parallel LLM calls to
re-format flight/hotel/weather data that the React UI already renders
natively (FlightResults.jsx, WeatherResults.jsx, etc.).
Those 4 calls have been replaced with pure-Python string building.
Only the trip-summary section still uses the LLM (1 call instead of 4).
"""

import logging
import re
from time import monotonic
from typing import Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.agents.prompts import FINAL_SYSTEM_PROMPT
from src.clients.llm import get_llm
from src.graph.state import TravelState
from src.utils.async_utils import bump_llm_calls
from src.utils.trip_budget import compute_budget, render_budget, turn_budget

log = logging.getLogger(__name__)


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class TripSummary(BaseModel):
    destination: str
    duration_days: int
    travelers: int
    focus: str
    key_note: Optional[str] = None


# ── Unicode cleanup ───────────────────────────────────────────────────────────

def clean_unicode(text: str) -> str:
    """Replace non-ASCII characters with plain equivalents."""
    replacements = {
        '\u2013': '-',   # en dash
        '\u2014': '-',   # em dash
        '\u2019': "'",   # right single quote
        '\u201c': '"',   # left double quote
        '\u201d': '"',   # right double quote
        '\u00a0': ' ',   # non-breaking space
        '\u2026': '...', # ellipsis
        '\u20ac': 'EUR', # euro sign
        '\xb0': ' degrees',
    }
    for unicode_char, ascii_char in replacements.items():
        text = text.replace(unicode_char, ascii_char)
    text = text.encode('ascii', 'ignore').decode('ascii')
    return text


def generate_trip_summary(user_query: str, flight_results: str, hotel_results: str,
                          weather_results: str, days: int, travelers: int) -> str:
    """
    Single LLM call: produce a 2–3 sentence human overview of the trip.
    Everything else is assembled from structured data without LLM.
    """
    prompt = (
        f"Write a concise 2-3 sentence trip overview in plain English. Omit prices, numbers and budget verdicts.\n\n"
        f"Request: {user_query}\n"
        "Reflect the requested pace and personal preferences in the overview.\n"
        "Omit flight details. The verified flight section is displayed separately.\n"
        "Leave visa requirements to the separate visa section. Never infer citizenship from departure city.\n"
        f"Hotels (excerpt): {hotel_results[:300]}\n"
        f"Weather (excerpt): {weather_results[:300]}\n\n"
        f"Mention destination, trip length ({days} days), number of travelers ({travelers}), "
        f"and one key highlight. Keep it friendly and practical."
    )
    started = monotonic()
    log.info("[summary] status=started")
    try:
        response = get_llm(agent="summary").invoke([
            SystemMessage(content=FINAL_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        summary = clean_unicode(response.content)
        log.info("[summary] status=completed elapsed=%.2fs", monotonic() - started)
        return summary
    except Exception as e:
        log.warning("[summary] status=fallback elapsed=%.2fs error=%s", monotonic() - started, type(e).__name__)
        return "Your trip details and current cost estimates are below."


# ── Main agent ────────────────────────────────────────────────────────────────

def final_agent(state: TravelState):
    user_query      = state["user_query"]
    flight_results  = state.get("flight_results", "")
    hotel_results   = state.get("hotel_results", "")
    weather_results = state.get("weather_results", "")
    itinerary       = state.get("itinerary", "")

    budget = turn_budget(state)
    days, travelers = budget["days"], budget["travelers"]
    user_query += "\nDestination: " + state.get("destination", "")

    summary = generate_trip_summary(
        user_query, flight_results, hotel_results, weather_results, days, travelers
    )

    if re.search(r"[$\d]|\b(budget|dollars?|affordable|costs?|USD|INR|JPY)\b", summary, re.I):
        summary = "Your trip details and current cost estimates are below."

    final_response = f"# Your {days}-Day Trip Plan\n\n"

    if state.get("itinerary_warning"):
        final_response += f"> {state['itinerary_warning']}\n\n"
    final_response += f"## Trip Summary\n\n{summary}\n\n"

    # Flight section: raw data from flight_agent (already human-readable text)
    if flight_results:
        final_response += f"## Flights\n\n{flight_results}\n\n"

    # Itinerary (already markdown from itinerary_agent)
    if itinerary:
        final_response += f"{itinerary}\n\n"

    final_response += render_budget(budget) + """

---

## Final Tips

- Book flights 2-3 months in advance for best prices
- Arrive at airport 3 hours before international flights
- Allow 90 minutes between landing and leaving airport
- Keep digital and physical copies of all bookings
- Purchase travel insurance for peace of mind
"""

    return {
        "answer":    final_response,
        "use_cheapest_hotel": budget["cheapest"],
        "budget": budget,
        "messages":  [],
        "llm_calls": bump_llm_calls(state, 1),   # only 1 LLM call now
    }
