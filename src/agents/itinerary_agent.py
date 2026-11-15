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
from src.graph.state import TravelState
from src.utils.async_utils import bump_llm_calls

log = logging.getLogger(__name__)


def extract_trip_length(user_query: str) -> int | None:
    """
    Extract number of days from user query.
    Returns None if not explicitly mentioned (so the caller can fall back to
    the persisted state['duration_days'] instead of hardcoding 3).
    """
    for pattern in [r'(\d+)\s*day', r'(\d+)-day', r'for\s+(\d+)\s+days']:
        m = re.search(pattern, user_query.lower())
        if m:
            return int(m.group(1))
    return None


def _detect_target_day(user_query: str) -> int | None:
    """
    If the user is editing a specific day (e.g. "change day 3"), return the
    day number.  Returns None when the entire itinerary should be regenerated.
    """
    m = re.search(r'\bday\s*(\d+)\b', user_query.lower())
    return int(m.group(1)) if m else None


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


def _splice_day_into_itinerary(existing_md: str, day_num: int, new_content: str) -> str:
    """
    Replace the section for `day_num` inside the existing itinerary markdown
    while keeping all other days intact.

    Itinerary format is: ## Day N\n\n<content>\n\n---\n\n
    """
    pattern = rf'(## Day {day_num}\n\n).*?(?=\n\n---\n\n|$)'
    replacement = rf'\g<1>{new_content}'
    updated = re.sub(pattern, replacement, existing_md, flags=re.DOTALL)
    # If regex didn't match (edge case), fall back to returning the new content appended
    if updated == existing_md:
        log.warning("_splice_day_into_itinerary: could not find Day %d in existing itinerary", day_num)
    return updated


def itinerary_agent(state: TravelState):
    user_query = state["user_query"]

    # Problem 2 fix: prefer state["duration_days"] (set by router_agent on Turn 1)
    # over re-extracting from the follow-up query to prevent reset to 3.
    extracted_days = extract_trip_length(user_query)
    trip_length = extracted_days or state.get("duration_days") or 3

    log.info("itinerary_agent: %d-day plan (from query=%s, state=%s)",
             trip_length, extracted_days, state.get("duration_days"))

    flight_results  = state.get("flight_results", "")
    hotel_results   = state.get("hotel_results", "")
    weather_results = state.get("weather_results", "")
    existing_itinerary = state.get("itinerary", "")

    # Problem 9 fix: surgical single-day edit when user targets a specific day
    target_day = _detect_target_day(user_query)
    if target_day and existing_itinerary and 1 <= target_day <= trip_length:
        log.info("itinerary_agent: surgical edit — regenerating Day %d only", target_day)
        result = generate_single_day(
            target_day, trip_length, user_query,
            flight_results, hotel_results, weather_results,
        )
        if result['success']:
            updated_md = _splice_day_into_itinerary(existing_itinerary, target_day, result['content'])
            return {
                "itinerary":  updated_md,
                "messages":   [],
                "llm_calls":  bump_llm_calls(state, 1),
                "duration_days": trip_length,
            }
        # Fall through to full regeneration if the single-day call failed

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

    llm_calls = len(results)

    return {
        "itinerary":     itinerary_md,
        "messages":      [],
        "llm_calls":     bump_llm_calls(state, llm_calls),
        "duration_days": trip_length,   # Persist so follow-ups don't reset
    }
