"""Run selected research in parallel, then optional itinerary work and one summary."""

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


def _after_research(state: TravelState):
    return "final_agent" if state["itinerary_mode"] == "preserve" else "itinerary_agent"


def _route_decision(state: TravelState):
    return [name + "_agent" for name in state["research_agents"]] or _after_research(state)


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

    # Parallel nodes finish in the same LangGraph step. Their shared
    # successor runs once with all the updates from that step.
    for name in ("flight", "hotel", "weather", "visa"):
        graph.add_conditional_edges(name + "_agent", _after_research,
                                    ["itinerary_agent", "final_agent"])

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
