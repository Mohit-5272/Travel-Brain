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
import logging
import os
import sys
import traceback
import uuid

from dotenv import load_dotenv

load_dotenv()

from src.config.session import Credentials, use_credentials
from src.graph.graph import get_travel_graph
from src.graph.runner import trip_result
from src.agents.router_agent import active_agents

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


def extract_preview(state_snapshot: dict, node_name: str) -> str:
    """Return a short preview string from a node's state snapshot."""
    key = NODE_STATE_KEY.get(node_name, "")
    value = state_snapshot.get(key, "")
    if not value:
        return ""
    text = str(value)
    # Return first 120 chars as a preview
    return text[:120].strip() + ("…" if len(text) > 120 else "")


class InvalidThread(Exception):
    pass


def checkpoint_id(snapshot):
    if not snapshot or not snapshot.values or snapshot.next:
        return None
    return snapshot.config.get("configurable", {}).get("checkpoint_id")


def run_turn(message, thread_id, *, resume, expected, streaming):
    """Use one checkpoint contract for JSON and streaming requests."""
    from langchain_core.messages import HumanMessage

    graph = get_travel_graph()
    config = {"configurable": {"thread_id": thread_id}}
    existing = graph.get_state(config)
    if resume:
        if not expected or checkpoint_id(existing) != expected:
            raise InvalidThread("Saved trip memory is unavailable or out of date. Start a new trip.")
    elif existing and existing.values:
        raise InvalidThread("This thread already exists. Start a new trip.")

    previous_calls = existing.values.get("llm_calls", 0) if resume else 0
    graph_input = {"messages": [HumanMessage(content=message)], "user_query": message}
    for step in graph.stream(graph_input, config=config, stream_mode="updates"):
        if not streaming:
            continue
        for node_name, state_updates in step.items():
            agent_id = NODE_TO_AGENT_ID.get(node_name, node_name)
            progress_data = {"preview": extract_preview(state_updates, node_name)}
            if node_name == "router_agent":
                progress_data["active_agents"] = active_agents(state_updates)
                progress_data["route"] = state_updates["route"]

            emit({
                "type":   "progress",
                "agent":  agent_id,
                "node":   node_name,
                "status": "done",
                "data":   progress_data,
            })

    snapshot = graph.get_state(config)
    completed = checkpoint_id(snapshot)
    if not completed or completed == expected:
        raise InvalidThread("Could not confirm completed memory. Start a new trip.")
    result = trip_result(snapshot.values, thread_id, previous_calls)
    emit({"success": True, "checkpoint_id": completed, "type": "done", **result})


def main():
    for name in ("src.agents.itinerary_agent", "src.agents.final_agent", "src.clients.groq_limits", "travel.flights"):
        agent_log = logging.getLogger(name)
        agent_log.setLevel(logging.INFO)
        agent_log.addHandler(logging.StreamHandler(sys.stderr))
        agent_log.propagate = False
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
            # Only a browser-supplied key should override agent-specific defaults.
            groq_api_key=request.get("groq_api_key") or None,
            database_url=request.get("database_url") or os.getenv("DATABASE_URL"),
        )

        with use_credentials(credentials):
            run_turn(message, thread_id, resume=request.get("resume") is True,
                     expected=request.get("checkpoint_id"), streaming=stream_mode)
    except InvalidThread as exc:
        emit({"type": "error", "success": False, "code": "INVALID_THREAD", "error": str(exc)})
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
