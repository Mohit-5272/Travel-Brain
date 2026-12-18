"""Shared state passed between every node of the travel graph."""

import operator
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage


class TravelState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    user_query: str
    passport_country: str  # ISO alpha-3, independent of the departure city
    pricing: dict
    flight_options: list[dict]
    budget: dict
    flight_results: str
    hotel_results: str
    use_cheapest_hotel: bool
    itinerary: str
    # Annotated with operator.add so parallel nodes (flight/hotel/weather)
    # can each increment it concurrently without INVALID_CONCURRENT_GRAPH_UPDATE.
    llm_calls: Annotated[int, operator.add]
    weather_results: str
    visa_results: str   # researched by visa_agent (runs in parallel with the other data agents)
    route: str
    research_agents: list[str]
    itinerary_mode: str  # preserve, edit or rebuild
    target_day: int | None
    itinerary_warning: str
    answer: str
    # ── Persistent trip entities (survive across follow-up turns) ─────────────
    destination: str    # e.g. "Tokyo" — extracted on Turn 1, reused on follow-ups
    origin: str         # e.g. "New York" — from "from <City>" in the original query
    duration_days: int  # e.g. 5 — prevents day-count reset to 3 on follow-ups
    travelers: int      # e.g. 2 — number of travelers
    trip_start_date: str  # e.g. "2026-10-12" — persistent start date for calendar


def initial_state(user_query: str) -> TravelState:
    """Build the empty state the graph starts from."""

    from langchain_core.messages import HumanMessage

    return {
        "messages": [HumanMessage(content=user_query)],
        "user_query": user_query,
        "passport_country": "",
        "pricing": {},
        "flight_options": [],
        "budget": {},
        "flight_results": "",
        "hotel_results": "",
        "use_cheapest_hotel": False,
        "weather_results": "",
        "visa_results": "",
        "itinerary": "",
        "llm_calls": 0,
        "route": "",
        "research_agents": [],
        "itinerary_mode": "preserve",
        "target_day": None,
        "itinerary_warning": "",
        "answer": "",
        # Trip entities — empty until router_agent/Turn 1 populates them
        "destination": "",
        "origin": "",
        "duration_days": 0,
        "travelers": 0,
        "trip_start_date": "",
    }
