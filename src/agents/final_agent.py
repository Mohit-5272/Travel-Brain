"""Assembles the user-facing answer from the other agents' results.

PERFORMANCE NOTE: The previous version made 4 parallel LLM calls to
re-format flight/hotel/weather data that the React UI already renders
natively (FlightResults.jsx, WeatherResults.jsx, etc.).
Those 4 calls have been replaced with pure-Python string building.
Only the trip-summary section still uses the LLM (1 call instead of 4).
"""

import json
import logging
import re
from typing import Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from src.agents.prompts import FINAL_SYSTEM_PROMPT
from src.clients.llm import get_llm
from src.graph.state import TravelState
from src.utils.async_utils import bump_llm_calls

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


# ── Trip-detail extraction (pure Python, no LLM) ─────────────────────────────

def extract_trip_details(user_query: str) -> dict:
    query_lower = user_query.lower()

    # Return 0 (falsy) when not found so the caller can fall back to state values.
    travelers = 0
    for pattern in [r'(\d+)\s+people', r'(\d+)\s+traveler', r'(\d+)\s+person', r'for\s+(\d+)\b(?!\s*(?:days?|nights?|hours?|weeks?)\b)']:
        m = re.search(pattern, query_lower)
        if m:
            travelers = int(m.group(1))
            break

    budget = None
    for pattern in [r'\$\s*(\d+(?:,\d{3})*)', r'under\s+\$\s*(\d+(?:,\d{3})*)', r'budget\s+of\s+\$\s*(\d+(?:,\d{3})*)']:
        m = re.search(pattern, user_query)
        if m:
            budget = float(m.group(1).replace(',', ''))
            break

    # Return 0 (falsy) when not found so caller can use state["duration_days"].
    days = 0
    for pattern in [r'(\d+)\s*day', r'(\d+)-day']:
        m = re.search(pattern, query_lower)
        if m:
            days = int(m.group(1))
            break

    return {'travelers': travelers, 'budget_usd': budget, 'days': days}


# ── Budget computation (pure Python, no LLM) ─────────────────────────────────

def compute_budget(flight_results: str, hotel_results: str, days: int, travelers: int) -> dict:
    flight_total = 0.0
    try:
        amounts = re.findall(r'\$\s*(\d+(?:,\d{3})*(?:\.\d{2})?)', flight_results)
        if amounts:
            flight_total = sum(float(a.replace(',', '')) for a in amounts) * travelers
    except Exception:
        pass

    hotel_nightly = 100.0
    try:
        hotel_data = json.loads(hotel_results) if hotel_results.startswith('[') else []
        if hotel_data:
            prices = [h.get('price_per_night_usd') for h in hotel_data if h.get('price_per_night_usd')]
            if prices:
                hotel_nightly = sum(prices) / len(prices)
    except Exception:
        pass

    nights          = max(days - 1, 1)
    hotel_total     = hotel_nightly * nights
    activities      = 50.0 * travelers * days
    meals           = 40.0 * travelers * days
    transport       = 20.0 * travelers * days
    subtotal        = flight_total + hotel_total + activities + meals + transport
    buffer          = subtotal * 0.15
    grand_total     = subtotal + buffer

    return {
        'flights_total_usd':         round(flight_total, 2),
        'hotels_total_usd':          round(hotel_total, 2),
        'activities_total_usd':      round(activities, 2),
        'meals_total_usd':           round(meals, 2),
        'transportation_total_usd':  round(transport, 2),
        'buffer_15_percent_usd':     round(buffer, 2),
        'grand_total_usd':           round(grand_total, 2),
    }


# ── Trip summary — the ONE remaining LLM call ─────────────────────────────────

def generate_trip_summary(user_query: str, flight_results: str, hotel_results: str,
                          weather_results: str, days: int, travelers: int) -> str:
    """
    Single LLM call: produce a 2–3 sentence human overview of the trip.
    Everything else is assembled from structured data without LLM.
    """
    prompt = (
        f"Write a concise 2-3 sentence trip overview in plain English.\n\n"
        f"Request: {user_query}\n"
        f"Flights (excerpt): {flight_results[:400]}\n"
        f"Hotels (excerpt): {hotel_results[:300]}\n"
        f"Weather (excerpt): {weather_results[:300]}\n\n"
        f"Mention destination, trip length ({days} days), number of travelers ({travelers}), "
        f"and one key highlight. Keep it friendly and practical."
    )
    try:
        response = get_llm().invoke([
            SystemMessage(content=FINAL_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        return clean_unicode(response.content)
    except Exception as e:
        log.warning("Trip summary LLM call failed: %s", e)
        return f"Your {days}-day trip is ready! All the details are organized below."


# ── Main agent ────────────────────────────────────────────────────────────────

def final_agent(state: TravelState):
    user_query      = state["user_query"]
    flight_results  = state.get("flight_results", "")
    hotel_results   = state.get("hotel_results", "")
    weather_results = state.get("weather_results", "")
    itinerary       = state.get("itinerary", "")

    trip = extract_trip_details(user_query)
    user_query += "\nDestination: " + state.get("destination", "")

    # Problem 2 fix: prefer persisted duration_days / travelers from state so
    # a follow-up like "find cheaper hotels" doesn't reset days to 3 or travelers to 2.
    days      = state.get("duration_days") or trip["days"] or 3
    travelers = trip['travelers'] if trip['travelers'] else (state.get("travelers")     or 2)
    budget_usd = trip['budget_usd']

    log.info("final_agent: %d travelers, %d days, budget $%s", travelers, days, budget_usd)

    # ── 1 LLM call: trip summary ──────────────────────────────────────────────
    summary = generate_trip_summary(
        user_query, flight_results, hotel_results, weather_results, days, travelers
    )

    # ── Budget (pure Python) ──────────────────────────────────────────────────
    budget = compute_budget(flight_results, hotel_results, days, travelers)
    grand  = budget['grand_total_usd']

    if budget_usd:
        if grand <= budget_usd:
            verdict = f"Within budget: ${grand:,.2f} of ${budget_usd:,.2f}"
        else:
            verdict = f"Over budget by ${grand - budget_usd:,.2f}: ${grand:,.2f} vs ${budget_usd:,.2f}"
    else:
        verdict = f"Estimated total: ${grand:,.2f}"

    # ── Assemble final answer (pure Python string, no LLM) ───────────────────
    # NOTE: flight/hotel/weather sections are intentionally brief here because
    # the React UI renders those as rich tab components (FlightResults.jsx,
    # WeatherResults.jsx, HotelResults.jsx) directly from the structured JSON.
    # The `answer` field only drives the "Plan" tab's markdown view.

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

    # Budget table
    nights = max(days - 1, 1)
    final_response += f"""## Estimated Budget (for {travelers} traveler{'s' if travelers != 1 else ''})

| Category | Amount |
|----------|--------|
| Flights | ${budget['flights_total_usd']:,.2f} |
| Hotels ({nights} nights) | ${budget['hotels_total_usd']:,.2f} |
| Activities | ${budget['activities_total_usd']:,.2f} |
| Meals | ${budget['meals_total_usd']:,.2f} |
| Local Transport | ${budget['transportation_total_usd']:,.2f} |
| Buffer (15%) | ${budget['buffer_15_percent_usd']:,.2f} |
| **Grand Total** | **${grand:,.2f}** |

{verdict}

*Note: Prices are estimates. Actual costs may vary.*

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
        "messages":  [],
        "llm_calls": bump_llm_calls(state, 1),   # only 1 LLM call now
    }
