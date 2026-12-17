"""Choose research and itinerary work independently for each turn."""

import datetime
import logging
import re

from langchain_core.messages import HumanMessage, SystemMessage

from src.clients.llm import get_llm
from src.graph.state import TravelState
from src.utils.budget_input import pricing_for_turn
from src.utils.flight_prices import user_fare
from src.utils.hotel_rates import hotel_prices

log = logging.getLogger(__name__)

ROUTER_SYSTEM_PROMPT = """You are a travel planning router.
Given a user message in an ongoing trip-planning conversation, classify
which part of the plan needs to be updated.

Reply with EXACTLY ONE word from this list:
  new_plan | hotel | itinerary | weather | flight | visa | summary

Rules:
- "new_plan": completely new destination, different dates, or the very first request
- "hotel": mentions hotel, accommodation, stay, room, hostel, resort, Airbnb, property, place to sleep
- "itinerary": mentions activities, day plan, morning/afternoon/evening, museums, food, adventure, schedule, things to do, attractions, sightseeing
- "weather": mentions weather, rain, climate, what to pack, temperature, season, forecast, conditions
- "flight": mentions flight, airline, airport, layover, connecting flight, fly, depart, arrive
- "visa": mentions visa, passport, entry requirements, immigration, border, documents
- "summary": mentions budget, packing list, insurance, final tips, overview, summary (NOT "cheaper" or "cost" alone — those may need hotel or flight updates)

Output only the single word, nothing else.
"""


# ── Entity extraction helpers ─────────────────────────────────────────────────

def _extract_destination_from_query(query: str) -> str:
    """Extract destination city/country using multiple regex patterns."""
    # Explicit lower-case destination switches such as "switch to tokyo".
    switch = re.search(
        r"\b(?:switch|change (?:the )?destination|move (?:the )?trip|trip) to "
        r"([a-z]+(?: (?!for\b|in\b|from\b|and\b|instead\b|on\b|next\b|with\b|please\b)[a-z]+)?)",
        query,
    )
    if switch and switch[1].split()[0] not in {"a", "the", "my", "include", "last", "be"}:
        return switch[1].title()
    # 1. "to <City>"
    m = re.search(r'\bto\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 2. "<City> trip"
    m = re.search(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+trip\b', query)
    if m:
        return m.group(1).strip()
    # A month in "hotels in July" is not a destination.
    query = re.sub(r"\bin\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\b", "", query)
    # 3. "in <City>"
    m = re.search(r'\bin\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 4. "visit[ing] <City>"
    m = re.search(r'\bvisit(?:ing)?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 5. "plan.*<City>" — catches "Plan a trip Tokyo"
    m = re.search(r'(?i:\bplan\s+(?:a\s+)?trip\s+)([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    return ""


def _extract_origin_from_query(query: str) -> str:
    """Extract origin city from 'from <City>' pattern."""
    m = re.search(r'\bfrom\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    return m.group(1).strip() if m else ""


def _extract_duration_from_query(query: str) -> int:
    """Extract number of days. Returns 0 if not found."""
    for pattern in [r'(\d+)\s*day', r'(\d+)-day', r'for\s+(\d+)\s+days']:
        m = re.search(pattern, query.lower())
        if m:
            return int(m.group(1))
    return 0


def _extract_travelers_from_query(query: str) -> int:
    """Extract traveler count. Returns 0 if not found."""
    q = query.lower()
    for pattern in [r'(\d+)\s+people', r'(\d+)\s+traveler', r'(\d+)\s+person', r'for\s+(\d+)\b(?![,.]\d|\s*(?:days?|nights?|hours?|weeks?|dollars?|rupees?|yen|usd|inr|jpy)\b)']:
        m = re.search(pattern, q)
        if m:
            return int(m.group(1))
    return 0


def _extract_start_date_from_query(query: str) -> str:
    """Extract start date as YYYY-MM-DD. Returns empty string if not found."""
    MONTHS = {
        "january": 1, "february": 2, "march": 3, "april": 4,
        "may": 5, "june": 6, "july": 7, "august": 8,
        "september": 9, "october": 10, "november": 11, "december": 12,
    }

    # Explicit YYYY-MM-DD
    m = re.search(r'\b(\d{4}-\d{2}-\d{2})\b', query)
    if m:
        return m.group(1)

    # Month name
    m = re.search(
        r'\b(january|february|march|april|may|june|july|august|'
        r'september|october|november|december)\b',
        query.lower()
    )
    if m:
        today = datetime.date.today()
        month_num = MONTHS[m.group(1)]
        year = today.year if month_num >= today.month else today.year + 1
        return f"{year}-{month_num:02d}-01"

    return ""


# ── Main router function ──────────────────────────────────────────────────────

RESEARCH = {
    "flight": r"\b(flights?|airlines?|airports?|layovers?|connecting|departures?|arrivals?|fly|flying|airfare)\b",
    "hotel": r"\b(hotels?|accommodations?|hostels?|resorts?|airbnb|property|place to sleep|somewhere to stay|lodging|cheaper stays?)\b",
    "weather": r"\b(weather|rain|climate|temperatures?|seasons?|forecasts?|conditions|what to pack)\b",
    "visa": r"\b(visas?|passports?|entry requirements?|immigration|border|documents?)\b",
}


def active_agents(plan):
    agents = list(plan["research_agents"])
    if plan["itinerary_mode"] != "preserve":
        agents.append("itinerary")
    return agents + ["final"]


def router_agent(state: TravelState) -> dict:
    query = state["user_query"]
    q = query.lower()
    research = [name for name, pattern in RESEARCH.items() if re.search(pattern, q)]
    day = re.search(r"\bday\s*(\d+)\b", q)
    previous_dest = state.get("destination", "")
    # A place to visit on one day is not a new trip destination.
    switch = re.search(r"\b(?:switch to|change (?:the )?destination|trip to|move (?:the )?trip)\b", q)
    dest = previous_dest
    if not day or switch or not previous_dest:
        dest = _extract_destination_from_query(query) or previous_dest
    duration = state.get("duration_days", 0)
    start = state.get("trip_start_date", "")
    # A forecast window or the date of a flight does not resize the trip.
    trip_change = re.search(r"\b(extend|shorten|resize|trip|vacation|travel dates|start date|make it|stay for)\b", q)
    if not research or trip_change or not state.get("itinerary") or dest.casefold() != previous_dest.casefold():
        duration = _extract_duration_from_query(query) or duration
        start = _extract_start_date_from_query(query) or start
    travelers = _extract_travelers_from_query(query) or state.get("travelers", 0)
    new_destination = dest.casefold() != previous_dest.casefold()
    pricing = pricing_for_turn(state, reset=new_destination)
    plan = {
        "pricing": pricing,
        "origin": _extract_origin_from_query(query) or state.get("origin", ""),
        "destination": dest, "duration_days": duration, "travelers": travelers,
        "trip_start_date": start, "itinerary_warning": "", "target_day": None,
    }
    changed = (new_destination
               or plan["origin"] != state.get("origin", "")
               or travelers != state.get("travelers", 0)
               or duration != state.get("duration_days", 0)
               or start != state.get("trip_start_date", ""))

    choice = re.search(r"\b(?:use|select|choose|pick)\s+(?:flight|hotel)(?: option)?\s*#?(\d+)\b", q)
    if changed or ("flight" in research and not choice):
        pricing.pop("flight_id", None)
    if changed or ("hotel" in research and not choice):
        pricing.pop("hotel_id", None)
    if choice and not changed:
        kind = "flight" if "flight" in choice[0] else "hotel"
        if kind == "flight":
            available = {fare["id"] for fare in state.get("flight_options", [])
                         if fare["coverage"] == pricing.get("coverage", "return")
                         and (not pricing.get("cabin") or pricing["cabin"] == fare["cabin"])}
        else:
            available = hotel_prices(state.get("hotel_results"))
        if choice[1] in available:
            pricing[kind + "_id"] = choice[1]
        else:
            pricing["selection_warning"] = f"That {kind} option is unavailable. Choose a listed, priced option."
        research = [name for name in research if name != kind]
    custom = user_fare(query, plan)
    if custom:
        plan.update(flight_options=[custom], flight_results="Using your supplied fare.")
        pricing["flight_id"] = "1"
        research = [name for name in research if name != "flight"]

    def full_plan():
        agents = [name for name in RESEARCH if name != "flight" or not custom]
        return {"flight_options": [], **plan, "route": "new_plan", "research_agents": agents,
                "itinerary_mode": "rebuild", "itinerary": "",
                **{name + "_results": "" for name in agents}}

    if changed or not state.get("itinerary"):
        return full_plan()

    action = r"(?:change|edit|update|replace|redo|revise|replan|rewrite|modify|regenerate|rebuild)"
    edit_day = re.search(rf"\b{action}\s+(?:my |the )?day\s*\d+", q)
    edit_plan = re.search(rf"\b{action}\s+(?:(?:my|the|entire|full) )*(?:itinerary|day plan|schedule)\b", q)
    keep_plan = re.search(r"\b(?:keep|preserve|leave|without changing|don't change|do not change) (?:the |my )?itinerary\b", q)
    activity = re.search(r"\b(activities|activity|museums?|adventure|things to do|attractions?|sightseeing|tour|landmark)\b", q)
    explicit = re.search(r"\b(itinerary|day plan|schedule)\b", q)
    summary = re.search(r"\b(packing list|insurance|tips|summary|summarize|overview|total cost|grand total|budget)\b", q)
    mode = "preserve"
    if keep_plan:
        mode = "preserve"
    elif day and (edit_day or edit_plan or activity or not (research or summary)):
        mode = "edit"
        plan["target_day"] = int(day[1])
    elif edit_plan or (not summary and (activity or (explicit and not research))):
        mode = "rebuild"
    elif not research and not summary and not (choice or custom) and pricing == state.get("pricing"):
        if re.search(r"\b(morning|afternoon|evening)\b", q):
            mode = "rebuild"
        else:
            plan["llm_calls"] = 1
            route = _classify(state, dest, duration, travelers, query)
            if route == "new_plan":
                return full_plan()
            if route in RESEARCH:
                research = [route]
            elif route == "itinerary":
                mode = "rebuild"

    route = "+".join(research) or ("summary" if mode == "preserve" else "itinerary")
    return {**plan, "route": route, "research_agents": research, "itinerary_mode": mode}


def _classify(state, dest, duration, travelers, user_query):
    try:
        recent_msgs = state.get("messages", [])[-4:]
        context_line = (
            f"Current Trip: {dest or 'Unknown'}, "
            f"{duration or '?'} days, "
            f"{travelers or '?'} traveler(s).\n"
            f"User Follow-up Request: {user_query}"
        )
        response = get_llm().invoke([
            SystemMessage(content=ROUTER_SYSTEM_PROMPT),
            *recent_msgs,
            HumanMessage(content=context_line),
        ])
        route = response.content.strip().lower().strip("'\"")
        valid = {"new_plan", "hotel", "itinerary", "weather", "flight", "visa", "summary"}
        if route not in valid:
            log.warning("router_agent: LLM returned invalid route '%s', preserving current itinerary", route)
            route = "summary"
    except Exception as exc:
        log.error("router_agent: LLM call failed (%s), preserving current itinerary", exc)
        route = "summary"

    return route
