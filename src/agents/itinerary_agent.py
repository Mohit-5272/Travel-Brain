"""Combines flight, hotel and weather results into a day-by-day itinerary.

Multi-Turn fixes applied (see Multi-Turn_fix.md):
  - Problem 2: duration_days read from state first; never resets to 3 on follow-ups
  - Problem 9: single-day surgical editing — only regenerates the targeted day,
               splices it back into the existing itinerary markdown
"""

import asyncio
from contextvars import ContextVar
import logging
import re

import httpx
from langchain_core.messages import HumanMessage, SystemMessage

from src.agents.prompts import ITINERARY_SYSTEM_PROMPT
from src.clients.groq_limits import DAY_TIMEOUT_SECONDS
from src.clients.llm import get_llm
from src.utils.trip_budget import turn_budget, flight_label
from src.graph.state import TravelState
from src.utils.async_utils import bump_llm_calls, run_async

log = logging.getLogger(__name__)
_day_label = ContextVar("itinerary_day_label", default="")


async def _log_response(response: httpx.Response):
    # The SDK can retry HTTP errors internally before the day deadline expires.
    if response.is_error:
        log.warning("%s http_status=%d", _day_label.get(), response.status_code)


async def generate_single_day(client, day_num: int, total_days: int, user_query: str,
                         flight_results: str, hotel_results: str,
                         weather_results: str, *, attempt: int = 1) -> dict:
    """Generate itinerary for a single day."""
    context = (("Flights", flight_results), ("Hotels", hotel_results), ("Weather", weather_results))
    prompt = "\n".join([
        f"Plan Day {day_num} of {total_days} only.",
        f"User Request: {user_query}",
        *(f"{name}: {value[:500]}" for name, value in context if value),
        "Detail morning, afternoon, evening, meals and practical tips as appropriate. "
        "Honor preferences, timing, diet and downtime. Group nearby stops for relaxed trips.",
    ])
    loop = asyncio.get_running_loop()
    started = loop.time()
    label = f"[itinerary] day={day_num}/{total_days} attempt={attempt}"
    token = _day_label.set(label)
    log.info("%s status=started", label)
    try:
        # Include SDK retries and rate-limit sleeps in this pass's time budget.
        async with asyncio.timeout(DAY_TIMEOUT_SECONDS):
            response = await client.ainvoke([
                SystemMessage(content=ITINERARY_SYSTEM_PROMPT),
                HumanMessage(content=prompt),
            ])
        log.info("%s status=completed elapsed=%.2fs", label, loop.time() - started)
        return {'day': day_num, 'content': response.content, 'success': True}
    except TimeoutError:
        log.warning("%s status=timeout elapsed=%.2fs", label, loop.time() - started)
    except Exception as e:
        log.error("%s status=failed elapsed=%.2fs error=%s", label, loop.time() - started, type(e).__name__)
    finally:
        _day_label.reset(token)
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
    return run_async(_plan(state))


async def _plan(state: TravelState):
    async with httpx.AsyncClient(event_hooks={"response": [_log_response]}) as transport:
        client = get_llm(agent="itinerary", http_async_client=transport)
        return await _generate(state, client)


async def _generate(state: TravelState, client):
    limiter = getattr(client, "limiter", None)

    def quota_exhausted():
        return limiter is not None and limiter.exhausted

    trip_length = state.get("duration_days") or 3
    user_query = state["user_query"]
    destination = state.get("destination")
    if destination:
        user_query += f"\nDestination: {destination}"
    pricing = turn_budget(state)
    costs = [
        ("cap", pricing["cap_usd"]),
        ("flight estimate", flight_label(pricing["flight"]) if pricing["flight"] else None),
        ("hotel/night", pricing["hotel_nightly_usd"]),
        ("food, transit and activities target", pricing["flexible_target"]),
    ]
    known = [f"{label} {value}" for label, value in costs if value is not None]
    if known:
        user_query += "\nGroup trip budget (USD): " + "; ".join(known)
    user_query += "\nFavor low-cost options if needed. Omit trip totals."
    flight_results = state.get("flight_results", "")
    hotel_results = state.get("hotel_results", "")
    weather_results = state.get("weather_results", "")

    async def plan_day(day, *, attempt=1):
        return await generate_single_day(client, day, trip_length, user_query,
                                         flight_results, hotel_results, weather_results, attempt=attempt)

    if state["itinerary_mode"] == "edit":
        target = state["target_day"]
        if target is None or not 1 <= target <= trip_length:
            return {"itinerary_warning": f"Day {target} is outside this {trip_length}-day trip. The itinerary is unchanged."}
        result = await plan_day(target)
        if result["success"] and result["content"].strip():
            updated = _splice_day_into_itinerary(state["itinerary"], target, result["content"])
            if updated is not None:
                return {"itinerary": updated, "llm_calls": 1}
        reason = limiter.warning() if quota_exhausted() else f"Could not update day {target}."
        return {"itinerary_warning": f"{reason} The itinerary is unchanged.",
                "llm_calls": 1}

    # Five async workers share the pending days. Each owns its retries.
    pending = iter(range(1, trip_length + 1))
    by_day = {}

    async def worker():
        for day in pending:
            if quota_exhausted():
                break
            by_day[day] = await plan_day(day)

    await asyncio.gather(*(worker() for _ in range(min(5, trip_length))))
    missing_days = [day for day in sorted(by_day) if not by_day[day]["success"]]
    llm_calls = len(by_day)
    if missing_days and not quota_exhausted():
        log.warning("itinerary_agent: retrying missing days: %s", missing_days)
        for day in missing_days:
            if quota_exhausted():
                break
            llm_calls += 1
            by_day[day] = await plan_day(day, attempt=2)
    results = [by_day[day] for day in sorted(by_day)]

    final_days = [r['day'] for r in results if r['success']]
    if len(final_days) != trip_length:
        log.error("itinerary_agent: expected %d days, got %d: %s", trip_length, len(final_days), final_days)

    warning = {}
    if quota_exhausted() and len(final_days) < trip_length:
        warning["itinerary_warning"] = limiter.warning()
        if not final_days:
            return {**warning, "itinerary": state.get("itinerary", ""), "llm_calls": llm_calls}
        results = [by_day.get(day) or {} for day in range(1, trip_length + 1)]
        for day, result in enumerate(results, 1):
            if not result.get("success"):
                result.update(day=day, content="Unavailable because the Groq quota was reached.")

    itinerary_md = f"# {trip_length}-Day Itinerary\n\n"
    for result in results:
        itinerary_md += f"## Day {result['day']}\n\n{result['content']}\n\n---\n\n"

    return {
        **warning,
        "itinerary":     itinerary_md,
        "messages":      [],
        "llm_calls":     bump_llm_calls(state, llm_calls),
        "duration_days": trip_length,   # Persist so follow-ups don't reset
    }
