"""Wires the agents together into the LangGraph workflow.

Multi-turn execution order:
  1. router_agent     — classifies the user query
  2. Conditional fan-out:
       "new_plan"  → flight_agent + hotel_agent + weather_agent + visa_agent (parallel)
       "hotel"     → hotel_agent
       "flight"    → flight_agent
       "weather"   → weather_agent
       "visa"      → visa_agent
       "itinerary" → itinerary_agent  (skips data agents)
       "summary"   → final_agent      (skips data + itinerary agents)
  3. itinerary_agent  (fan-in from whichever data agents ran)
  4. final_agent      (assembles the user-facing answer)
  → END

For follow-up queries the router re-runs only the agent(s) relevant to
the user's question, then regenerates the itinerary + final summary with
all previously-accumulated state from the PostgreSQL checkpointer.
"""

from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from src.agents.final_agent import final_agent
from src.agents.flight_agent import flight_agent
from src.agents.hotel_agent import hotel_agent
from src.agents.itinerary_agent import itinerary_agent
from src.agents.router_agent import router_agent
from src.agents.visa_agent import visa_agent
from src.agents.weather_agent import weather_agent
from src.clients.checkpointer import get_checkpointer
from src.config.session import require, resolve_database_url
from src.graph.state import TravelState


def _route_decision(state: TravelState):
    """
    Conditional edge function called after router_agent.
    Returns the next node name (str) or a list of node names for parallel fan-out.
    LangGraph >=0.1.11 supports returning a list directly for parallel dispatch.
    """
    route = state.get("route", "new_plan")

    if route == "new_plan":
        # Fan-out: all four data agents run in parallel
        return ["flight_agent", "hotel_agent", "weather_agent", "visa_agent"]

    return {
        "hotel":     "hotel_agent",
        "flight":    "flight_agent",
        "weather":   "weather_agent",
        "visa":      "visa_agent",
        "itinerary": "itinerary_agent",
        "summary":   "final_agent",
    }.get(route, ["flight_agent", "hotel_agent", "weather_agent", "visa_agent"])


def build_graph() -> StateGraph:
    """Build the uncompiled graph. Useful for tests and for visualisation."""

    graph = StateGraph(TravelState)

    # ── Nodes ────────────────────────────────────────────────────────────────
    graph.add_node("router_agent",    router_agent)
    graph.add_node("flight_agent",    flight_agent)
    graph.add_node("hotel_agent",     hotel_agent)
    graph.add_node("weather_agent",   weather_agent)
    graph.add_node("visa_agent",      visa_agent)
    graph.add_node("itinerary_agent", itinerary_agent)
    graph.add_node("final_agent",     final_agent)

    # ── Entry point → router ─────────────────────────────────────────────────
    graph.add_edge(START, "router_agent")

    # ── Conditional fan-out from router ─────────────────────────────────────
    # path_map lists every possible destination so LangGraph can validate edges.
    graph.add_conditional_edges(
        "router_agent",
        _route_decision,
        [
            "flight_agent",
            "hotel_agent",
            "weather_agent",
            "visa_agent",
            "itinerary_agent",
            "final_agent",
        ],
    )

    # ── Data agents → itinerary (fan-in) ─────────────────────────────────────
    # LangGraph waits only for the predecessor nodes that were ACTUALLY
    # scheduled in the current execution, so targeted updates (e.g. only
    # hotel_agent) do not deadlock waiting for the other three.
    graph.add_edge("flight_agent",  "itinerary_agent")
    graph.add_edge("hotel_agent",   "itinerary_agent")
    graph.add_edge("weather_agent", "itinerary_agent")
    graph.add_edge("visa_agent",    "itinerary_agent")

    # ── Sequential final synthesis ───────────────────────────────────────────
    graph.add_edge("itinerary_agent", "final_agent")
    graph.add_edge("final_agent", END)

    return graph


@lru_cache(maxsize=4)
def _compiled_graph(database_url: str):
    return build_graph().compile(checkpointer=get_checkpointer(database_url))


def get_travel_graph():
    """
    Compile the graph against whichever database the current session
    resolves to. One compiled graph is cached per distinct URL.
    """

    require("DATABASE_URL")

    return _compiled_graph(resolve_database_url())
