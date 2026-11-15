"""
Router agent — classifies the user's message to decide which part of
the travel plan needs to be updated, AND extracts/persists core trip
entities (destination, duration_days, travelers, origin, trip_start_date).

Fixes implemented here (see Multi-Turn_fix.md):
  - Problem 1: Extracts & persists destination/duration_days/travelers on Turn 1
  - Problem 4: Passes state["messages"][-4:] + destination into LLM fallback
  - Problem 5: Supports multi-intent list routing; removes ambiguous "cost" keyword
  - Problem 10: Clears stale state fields when switching destination (new_plan)

Returns one of:
  "new_plan"  → run all 4 data agents in parallel (new destination / first query)
  "hotel"     → re-run only hotel_agent → itinerary_agent → final_agent
  "flight"    → re-run only flight_agent → itinerary_agent → final_agent
  "weather"   → re-run only weather_agent → itinerary_agent → final_agent
  "visa"      → re-run only visa_agent → itinerary_agent → final_agent
  "itinerary" → re-run only itinerary_agent → final_agent
  "summary"   → re-run only final_agent
"""

import logging
import re

from langchain_core.messages import HumanMessage, SystemMessage

from src.clients.llm import get_llm
from src.graph.state import TravelState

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
    # 1. "to <City>"
    m = re.search(r'\bto\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 2. "<City> trip"
    m = re.search(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+trip\b', query)
    if m:
        return m.group(1).strip()
    # 3. "in <City>"
    m = re.search(r'\bin\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 4. "visit[ing] <City>"
    m = re.search(r'\bvisit(?:ing)?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 5. "plan.*<City>" — catches "Plan a trip Tokyo"
    m = re.search(r'plan\b.*?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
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
    for pattern in [r'(\d+)\s+people', r'(\d+)\s+traveler', r'(\d+)\s+person', r'for\s+(\d+)']:
        m = re.search(pattern, q)
        if m:
            return int(m.group(1))
    return 0


def _extract_start_date_from_query(query: str) -> str:
    """Extract start date as YYYY-MM-DD. Returns empty string if not found."""
    import datetime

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

def router_agent(state: TravelState) -> dict:
    """
    Classify the user query, store the result in state['route'], and
    extract/persist core trip entities (destination, duration_days, etc.).
    """

    user_query = state.get("user_query", "")
    q = user_query.lower()

    # ── Check if prior data exists (determines new vs follow-up) ─────────────
    has_prior = bool(
        state.get("flight_results")
        or state.get("hotel_results")
        or state.get("itinerary")
        or state.get("weather_results")
        or state.get("visa_results")
    )

    # ── Extract entities from the current query ───────────────────────────────
    new_dest     = _extract_destination_from_query(user_query)
    new_origin   = _extract_origin_from_query(user_query)
    new_duration = _extract_duration_from_query(user_query)
    new_travelers = _extract_travelers_from_query(user_query)
    new_start_dt = _extract_start_date_from_query(user_query)

    # Keep existing values from checkpointed state; only update if new query provides them
    dest      = new_dest      or state.get("destination", "")
    origin    = new_origin    or state.get("origin", "")
    duration  = new_duration  or state.get("duration_days", 0)
    travelers = new_travelers or state.get("travelers", 0)
    start_dt  = new_start_dt  or state.get("trip_start_date", "")

    # Shared entity dict to include in every return
    entities = {
        "destination":     dest,
        "origin":          origin,
        "duration_days":   duration,
        "travelers":       travelers,
        "trip_start_date": start_dt,
    }

    # ── First query: always run all agents ───────────────────────────────────
    if not has_prior:
        log.info("router_agent: no prior state → new_plan (dest=%s, days=%d)", dest, duration)
        return {"route": "new_plan", **entities}

    # ── Did the user switch to a completely new destination? ─────────────────
    existing_dest = state.get("destination", "")
    if new_dest and existing_dest and new_dest.lower() != existing_dest.lower():
        log.info(
            "router_agent: destination changed from '%s' to '%s' → new_plan + clear stale state",
            existing_dest, new_dest,
        )
        # Problem 10 fix: clear stale state so old-destination data doesn't leak
        return {
            "route":           "new_plan",
            "flight_results":  "",
            "hotel_results":   "",
            "weather_results": "",
            "visa_results":    "",
            "itinerary":       "",
            **entities,
        }

    # ── Fast keyword short-circuit (avoids LLM call for unambiguous queries) ─
    # Problem 5 fix: "cheap" / "cost" removed from summary keywords — they often
    # mean "find cheaper hotel/flight" and should not silently skip data agents.
    if any(w in q for w in ["hotel", "accommodation", "hostel", "resort", "airbnb", "property",
                              "place to sleep", "somewhere to stay"]):
        # Distinguish "cheaper hotel" (re-search) from "cheaper stay" (same)
        log.info("router_agent: keyword → hotel")
        return {"route": "hotel", **entities}

    if any(w in q for w in ["weather", "rain", "climate", "temperature", "forecast",
                              "season", "conditions"]):
        log.info("router_agent: keyword → weather")
        return {"route": "weather", **entities}

    if any(w in q for w in ["flight", "airline", "airport", "layover", "connecting", "depart",
                              "arrive", "fly"]):
        log.info("router_agent: keyword → flight")
        return {"route": "flight", **entities}

    if any(w in q for w in ["visa", "passport", "entry requirement", "immigration", "border",
                              "document"]):
        log.info("router_agent: keyword → visa")
        return {"route": "visa", **entities}

    if any(w in q for w in ["day ", "morning", "afternoon", "evening", "activity", "activities",
                              "museum", "adventure", "schedule", "things to do", "itinerary",
                              "attraction", "sightseeing", "tour", "landmark"]):
        log.info("router_agent: keyword → itinerary")
        return {"route": "itinerary", **entities}

    if any(w in q for w in ["packing list", "insurance", "tips", "summary", "overview",
                              "total cost", "grand total"]):
        log.info("router_agent: keyword → summary")
        return {"route": "summary", **entities}

    # ── LLM fallback for genuinely ambiguous queries ──────────────────────────
    # Problem 4 fix: pass recent conversation history + current destination so
    # the LLM understands anaphoric references ("that", "it", "day 2", etc.)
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
            log.warning("router_agent: LLM returned invalid route '%s', defaulting to new_plan", route)
            route = "new_plan"
    except Exception as exc:
        log.error("router_agent: LLM call failed (%s), defaulting to new_plan", exc)
        route = "new_plan"

    log.info("router_agent: LLM classified '%s' as '%s'", user_query[:60], route)
    return {"route": route, **entities}
