"""Entry point the API layer calls to run one travel planning request."""

import uuid
from datetime import date

from src.config.session import require
from src.graph.graph import get_travel_graph
from src.utils.trip_budget import flight_label, render_budget
from langchain_core.messages import HumanMessage


def run_travel_agent(user_input: str, thread_id: str | None = None) -> dict:
    # Check everything up front so the caller learns about every missing key
    # at once, rather than one per failed attempt.
    require("GROQ_API_KEY", "DATABASE_URL")

    if not thread_id:
        thread_id = f"user_{uuid.uuid4().hex}"

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    graph = get_travel_graph()
    previous = graph.get_state(config)
    before = previous.values.get("llm_calls", 0) if previous else 0
    result = graph.invoke({"messages": [HumanMessage(content=user_input)], "user_query": user_input},
                          config=config)
    return trip_result(result, thread_id, before)


def trip_result(state, thread_id, previous_calls):
    """Read the completed state so skipped fields persist and explicit clears take effect."""
    messages = state.get("messages", [])
    budget = state.get("budget") or {}
    fare = budget.get("flight")
    return {
        "budget": budget,
        "budget_markdown": render_budget(budget) if budget else "",
        "flight_results_json": {
            **fare, "total_price": flight_label(fare),
            "guidance": "" if fare.get("provider") else state.get("flight_results", ""),
            "options": state.get("flight_options", []),
        } if fare else None,
        "thread_id": thread_id,
        "turn": {
            "route": state.get("route", ""),
            "research": state.get("research_agents", []),
            "itinerary": state.get("itinerary_mode", "preserve"),
            "day": state.get("target_day"),
        },
        "answer": state.get("answer") or (messages[-1].content if messages else ""),
        **{key: state.get(key, "") for key in (
            "flight_results", "hotel_results", "weather_results", "visa_results",
            "itinerary", "destination", "itinerary_warning",
        )},
        "start_date": state.get("trip_start_date") or date.today().isoformat(),
        "llm_calls": state.get("llm_calls", 0) - previous_calls,
    }


if __name__ == "__main__":
    # Run with:  python -m src.graph.runner
    user_query = (
        "I want to plan a trip to Paris in July. "
        "Can you help me find flights, hotels, and an itinerary?"
    )

    output = run_travel_agent(user_query, thread_id="test_thread_001")
    print(output["answer"])
