"""Combines flight, hotel and weather results into a day-by-day itinerary.

Multi-Turn fixes applied (see Multi-Turn_fix.md):
  - Problem 2: duration_days read from state first; never resets to 3 on follow-ups
  - Problem 9: single-day surgical editing — only regenerates the targeted day,
               splices it back into the existing itinerary markdown
"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from langchain_core.messages import HumanMessage, SystemMessage

from src.agents.prompts import ITINERARY_SYSTEM_PROMPT
from src.clients.llm import get_llm
from src.utils.trip_budget import turn_budget, flight_label
from src.graph.state import TravelState
from src.utils.async_utils import bump_llm_calls

log = logging.getLogger(__name__)


def generate_single_day(day_num: int, total_days: int, user_query: str,
                         flight_results: str, hotel_results: str,
                         weather_results: str) -> dict:
    """Generate itinerary for a single day."""
    prompt = f"""
Create a detailed itinerary for Day {day_num} of {total_days}.

User Request: {user_query}

Flights: {flight_results[:500]}
Hotels: {hotel_results[:500]}
Weather: {weather_results[:500]}

Generate Day {day_num} with:
- Morning activities (8am-12pm)
- Afternoon activities (12pm-6pm)
- Evening activities (6pm-11pm)
- Dining recommendations
- Practical tips

Keep it realistic and budget-aware.
"""
    try:
        response = get_llm().invoke([
            SystemMessage(content=ITINERARY_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        log.info(
            "Day %d generation - finish_reason: %s",
            day_num,
            getattr(response.response_metadata, 'finish_reason', 'N/A'),
        )
        return {'day': day_num, 'content': response.content, 'success': True}
    except Exception as e:
        log.error("Failed to generate day %d: %s", day_num, e)
        return {'day': day_num, 'content': f"Day {day_num}: Planning in progress...", 'success': False}


def _splice_day_into_itinerary(existing_md: str, day_num: int, new_content: str) -> str | None:
    """
    Replace the section for `day_num` inside the existing itinerary markdown
    while keeping all other days intact.

    Itinerary format is: ## Day N\n\n<content>\n\n---\n\n
    """
    pattern = rf"(^## Day {day_num}\n\n).*?(?=\n\n---\n\n(?:## Day \d+\n|\Z)|^## Day \d+\n|\Z)"
    updated, count = re.subn(pattern, lambda match: match[1] + new_content,
                             existing_md, count=1, flags=re.DOTALL | re.MULTILINE)
    return updated if count else None


def itinerary_agent(state: TravelState):
    trip_length = state.get("duration_days") or 3
    user_query = state["user_query"] + "\nDestination: " + state.get("destination", "")
    pricing = turn_budget(state)
    user_query += ("\nPlanning constraints in USD for the party: "
                   f"cap {pricing['cap_usd']}, flight estimate {flight_label(pricing['flight'])}, "
                   f"hotel nightly {pricing['hotel_nightly_usd']}, remaining activities, food and transit "
                   f"target for the trip {pricing['flexible_target']}. None means unknown. "
                   "Prefer low-cost activities when funds are tight. Do not quote a trip total.")
    flight_results = state.get("flight_results", "")
    hotel_results = state.get("hotel_results", "")
    weather_results = state.get("weather_results", "")

    if state["itinerary_mode"] == "edit":
        target = state["target_day"]
        if target is None or not 1 <= target <= trip_length:
            return {"itinerary_warning": f"Day {target} is outside this {trip_length}-day trip. The itinerary is unchanged."}
        result = generate_single_day(target, trip_length, user_query,
                                     flight_results, hotel_results, weather_results)
        if result["success"] and result["content"].strip():
            updated = _splice_day_into_itinerary(state["itinerary"], target, result["content"])
            if updated is not None:
                return {"itinerary": updated, "llm_calls": 1}
        return {"itinerary_warning": f"Could not update day {target}. The itinerary is unchanged.",
                "llm_calls": 1}

    # Full regeneration path — all days in parallel
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [
            executor.submit(
                generate_single_day, day, trip_length, user_query,
                flight_results, hotel_results, weather_results,
            )
            for day in range(1, trip_length + 1)
        ]
        results = [f.result() for f in futures]

    results.sort(key=lambda x: x['day'])

    # Retry missing days once
    generated_days = [r['day'] for r in results if r['success']]
    missing_days   = [d for d in range(1, trip_length + 1) if d not in generated_days]
    if missing_days:
        log.warning("itinerary_agent: retrying missing days: %s", missing_days)
        for day in missing_days:
            retry = generate_single_day(
                day, trip_length, user_query,
                flight_results, hotel_results, weather_results,
            )
            for i, r in enumerate(results):
                if r['day'] == retry['day'] and not r['success']:
                    results[i] = retry

    final_days = [r['day'] for r in results if r['success']]
    if len(final_days) != trip_length:
        log.error("itinerary_agent: expected %d days, got %d: %s", trip_length, len(final_days), final_days)

    itinerary_md = f"# {trip_length}-Day Itinerary\n\n"
    for result in results:
        itinerary_md += f"## Day {result['day']}\n\n{result['content']}\n\n---\n\n"

    llm_calls = len(results) + len(missing_days)

    return {
        "itinerary":     itinerary_md,
        "messages":      [],
        "llm_calls":     bump_llm_calls(state, llm_calls),
        "duration_days": trip_length,   # Persist so follow-ups don't reset
    }
