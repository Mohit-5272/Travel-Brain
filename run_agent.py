"""
Stdin/stdout bridge for the travel agent.

Express.js spawns this script as a child process, sends a JSON request on
stdin, and reads the JSON result from stdout.  No web server, no FastAPI.

Usage:
    echo '{"message":"Plan a trip to Paris"}' | uv run python run_agent.py

Streaming mode (stream: true in request):
    Each LangGraph node completion emits one JSON line:
      {"type":"progress","agent":"flight_agent","status":"done","data":{...}}
    Final line when all done:
      {"type":"done","thread_id":"...","answer":"...","flight_results":"...",...}
    On error:
      {"type":"error","error":"...","missing":[...]}
"""

import json
import os
import re
import sys
import traceback
import uuid

from dotenv import load_dotenv

load_dotenv()

from src.config.session import Credentials, use_credentials
from src.graph.graph import get_travel_graph

# Map LangGraph node names → human-readable agent IDs used by the frontend
NODE_TO_AGENT_ID = {
    "router_agent":    "router",      # multi-turn: classifies the query
    "flight_agent":    "flight",
    "hotel_agent":     "hotel",
    "weather_agent":   "weather",
    "visa_agent":      "visa",
    "itinerary_agent": "itinerary",
    "final_agent":     "final",
}

# State keys each node is responsible for — used to extract partial results
NODE_STATE_KEY = {
    "router_agent":    "route",       # multi-turn: routing decision
    "flight_agent":    "flight_results",
    "hotel_agent":     "hotel_results",
    "weather_agent":   "weather_results",
    "visa_agent":      "visa_results",
    "itinerary_agent": "itinerary",
    "final_agent":     "answer",
}


def emit(obj: dict) -> None:
    """Print one JSON line to stdout and flush immediately."""
    print(json.dumps(obj, default=str), flush=True)


def extract_calendar_meta(message: str) -> dict:
    """
    Extract destination and an approximate start date from the user query.
    Both values are best-effort and used only for the iCal export on the frontend.

    Returns:
        {
          "destination": str,   e.g. "Tokyo"
          "start_date":  str,   e.g. "2026-03-15"  (or today if month only given)
        }
    """
    destination = ""
    start_date = ""

    # Destination: try multiple patterns in priority order so queries like
    # "a 5 day Paris trip", "in Rome", or "visiting Tokyo" are all captured.

    # 1. "to <City>" — e.g. "fly to Bangkok"
    dest_m = re.search(r'\bto\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', message)
    if dest_m:
        destination = dest_m.group(1).strip()

    # 2. "<City> trip" — e.g. "a 5 day Paris trip"
    if not destination:
        dest_m = re.search(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+trip\b', message)
        if dest_m:
            destination = dest_m.group(1).strip()

    # 3. "in <City>" — e.g. "spend 3 days in Rome"
    if not destination:
        dest_m = re.search(r'\bin\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', message)
        if dest_m:
            destination = dest_m.group(1).strip()

    # 4. "visit[ing] <City>" — e.g. "I want to visit Barcelona"
    if not destination:
        dest_m = re.search(r'\bvisit(?:ing)?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', message)
        if dest_m:
            destination = dest_m.group(1).strip()

    # Month name → map to a fixed day-of-month in the current/next year
    MONTHS = {
        "january": 1, "february": 2, "march": 3, "april": 4,
        "may": 5, "june": 6, "july": 7, "august": 8,
        "september": 9, "october": 10, "november": 11, "december": 12,
    }
    month_m = re.search(
        r'\b(january|february|march|april|may|june|july|august|'
        r'september|october|november|december)\b',
        message.lower()
    )
    if month_m:
        import datetime
        today = datetime.date.today()
        month_num = MONTHS[month_m.group(1)]
        year = today.year if month_num >= today.month else today.year + 1
        start_date = f"{year}-{month_num:02d}-01"

    # Explicit YYYY-MM-DD in the query overrides the month guess
    date_m = re.search(r'\b(\d{4}-\d{2}-\d{2})\b', message)
    if date_m:
        start_date = date_m.group(1)

    # Fallback to today
    if not start_date:
        import datetime
        start_date = datetime.date.today().isoformat()

    return {"destination": destination, "start_date": start_date}


def extract_preview(state_snapshot: dict, node_name: str) -> str:
    """Return a short preview string from a node's state snapshot."""
    key = NODE_STATE_KEY.get(node_name, "")
    value = state_snapshot.get(key, "")
    if not value:
        return ""
    text = str(value)
    # Return first 120 chars as a preview
    return text[:120].strip() + ("…" if len(text) > 120 else "")


def run_streaming(message: str, thread_id: str, credentials: Credentials) -> None:
    """
    Run the travel agent with graph.stream(), emitting one JSON event line
    per completed LangGraph node.  All MCP/API calls happen inside the graph
    exactly as before — nothing is faked.

    IMPORTANT: graph.stream() with default stream_mode="updates" yields
    { node_name: { only_the_keys_that_node_set } } for each step.
    That means the last step only contains what final_agent set — NOT the
    full accumulated state.  We must merge each step's updates ourselves.

    Multi-turn follow-ups:
    For an existing thread_id we pass only {"messages", "user_query"} as
    graph input.  The PostgreSQL checkpointer restores all previous state
    (flight_results, hotel_results, etc.) automatically, so targeted updates
    do NOT overwrite unchanged fields with empty strings.
    """
    from langchain_core.messages import HumanMessage

    graph = get_travel_graph()
    config = {"configurable": {"thread_id": thread_id}}

    # Accumulate state across all steps — mimics what .invoke() does internally
    accumulated: dict = {
        "flight_results":  "",
        "hotel_results":   "",
        "weather_results": "",
        "visa_results":    "",
        "itinerary":       "",
        "llm_calls":       0,
        "messages":        [],
        # Trip entity fields — pre-populated from checkpoint for follow-ups
        "destination":     "",
        "origin":          "",
        "duration_days":   0,
        "travelers":       0,
        "trip_start_date": "",
    }

    # Pre-populate from the checkpointer for follow-up queries so the "done"
    # event always carries the full picture (unchanged fields included).
    try:
        existing = graph.get_state(config)
        if existing and existing.values:
            for key in ("flight_results", "hotel_results", "weather_results",
                        "visa_results", "itinerary",
                        "destination", "origin", "duration_days",
                        "travelers", "trip_start_date"):
                val = existing.values.get(key)
                if val:
                    accumulated[key] = val
    except Exception:
        pass  # First call or checkpointer unavailable — start fresh

    # Minimal input: only new message + user_query.
    # For existing threads the checkpointer provides all other state fields,
    # preventing previous results from being overwritten with empty strings.
    # For brand-new threads the router_agent detects no prior state and routes
    # to "new_plan", which fans out to all 4 data agents exactly as before.
    graph_input = {
        "messages":   [HumanMessage(content=message)],
        "user_query": message,
    }

    for step in graph.stream(graph_input, config=config):
        # With a parallel fan-out graph, a single step can contain updates
        # from MULTIPLE nodes that completed concurrently.
        # Iterate over every node in this step (usually 1, but can be >1).
        for node_name, state_updates in step.items():
            # Merge updates into accumulated state.
            # messages uses operator.add reducer → extend, not replace.
            for key, value in state_updates.items():
                if key == "messages":
                    if isinstance(value, list):
                        accumulated["messages"].extend(value)
                    else:
                        accumulated["messages"].append(value)
                else:
                    # llm_calls uses operator.add — add the increment, don't replace
                    if key == "llm_calls":
                        accumulated[key] = accumulated.get(key, 0) + (value or 0)
                    elif value is not None and value != "":
                        accumulated[key] = value

            agent_id = NODE_TO_AGENT_ID.get(node_name, node_name)
            preview  = extract_preview(state_updates, node_name)

            # Problem 7 fix: for the router node, include which agents are active
            # so the frontend can mark skipped agents as "retained".
            progress_data: dict = {"preview": preview}
            if node_name == "router_agent":
                route = state_updates.get("route", accumulated.get("route", "new_plan"))
                ROUTE_TO_ACTIVE = {
                    "new_plan":  ["flight", "hotel", "weather", "visa", "itinerary", "final"],
                    "hotel":     ["hotel", "itinerary", "final"],
                    "flight":    ["flight", "itinerary", "final"],
                    "weather":   ["weather", "itinerary", "final"],
                    "visa":      ["visa", "itinerary", "final"],
                    "itinerary": ["itinerary", "final"],
                    "summary":   ["final"],
                }
                progress_data["active_agents"] = ROUTE_TO_ACTIVE.get(route, ["flight", "hotel", "weather", "visa", "itinerary", "final"])
                progress_data["route"] = route

            emit({
                "type":   "progress",
                "agent":  agent_id,
                "node":   node_name,
                "status": "done",
                "data":   progress_data,
            })

    # All nodes done — emit the full accumulated result
    messages = accumulated["messages"]
    final_answer = messages[-1].content if messages else ""

    # Extract destination + start_date for the frontend iCal export.
    # Problem 6 fix: use the persistent destination from state/accumulated first,
    # only falling back to regex on the current message if still empty.
    cal_meta = extract_calendar_meta(message)
    dest_for_emit     = accumulated.get("destination") or cal_meta["destination"]
    start_date_for_emit = accumulated.get("trip_start_date") or cal_meta["start_date"]

    emit({
        "type":            "done",
        "thread_id":       thread_id,
        "answer":          final_answer,
        "flight_results":  accumulated.get("flight_results", ""),
        "hotel_results":   accumulated.get("hotel_results", ""),
        "weather_results": accumulated.get("weather_results", ""),
        "visa_results":    accumulated.get("visa_results", ""),
        "itinerary":       accumulated.get("itinerary", ""),
        "llm_calls":       accumulated.get("llm_calls", 0),
        # Calendar export metadata (used by frontend iCal utility)
        "destination":     dest_for_emit,
        "start_date":      start_date_for_emit,
    })


def run_blocking(message: str, thread_id: str, credentials: Credentials) -> None:
    """
    Original blocking mode: graph.invoke() — waits until fully done then
    prints one JSON result.  Kept for backward compatibility.
    """
    from src.graph.runner import run_travel_agent

    result = run_travel_agent(user_input=message, thread_id=thread_id)

    emit({
        "success":         True,
        "thread_id":       result["thread_id"],
        "answer":          result["answer"],
        "flight_results":  result.get("flight_results", ""),
        "hotel_results":   result.get("hotel_results", ""),
        "weather_results": result.get("weather_results", ""),
        "itinerary":       result.get("itinerary", ""),
        "llm_calls":       result.get("llm_calls", 0),
    })


def main():
    try:
        raw = sys.stdin.read()
        request = json.loads(raw)

        message = request.get("message", "").strip()
        if not message:
            emit({"success": False, "error": "Message cannot be empty."})
            return

        thread_id = request.get("thread_id") or f"user_{uuid.uuid4().hex}"
        stream_mode = bool(request.get("stream", False))

        credentials = Credentials(
            groq_api_key=request.get("groq_api_key") or os.getenv("GROQ_API_KEY"),
            database_url=request.get("database_url") or os.getenv("DATABASE_URL"),
        )

        with use_credentials(credentials):
            if stream_mode:
                run_streaming(message, thread_id, credentials)
            else:
                run_blocking(message, thread_id, credentials)

    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        emit({
            "type":    "error",
            "error":   str(e),
            "missing": getattr(e, "missing", []),
            # Also emit success=False so old blocking consumers still work
            "success": False,
        })


if __name__ == "__main__":
    main()
