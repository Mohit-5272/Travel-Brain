"""Flight schedules and party fares from Google Flights through SerpApi MCP."""
import logging
from time import monotonic

from langchain_core.messages import AIMessage

from src.config import settings
from src.graph.state import TravelState
from src.mcp_servers.flights import FlightSearchError
from src.utils.async_utils import run_async
from src.utils.google_flights import fetch_options, search_params

log = logging.getLogger("travel.flights")


def describe(options):
    if not options:
        return "No complete, verified flight fares found. Try other dates or airports."
    lines = ["Google Flights via SerpApi. Local airport times and USD party fares at search time."]
    for fare in options:
        lines.append(f"**Option {fare['id']}** | One way | {fare['cabin']} | USD {fare['amount']} "
                     f"for {fare['travelers']} | Retrieved {fare['retrieved_at']}")
        for leg in fare["legs"]:
            for segment in leg["segments"]:
                lines.append(f"- {segment['airline']} {segment['number']} | "
                             f"{segment['from']} {segment['departure']} to {segment['to']} {segment['arrival']}")
            if leg["layover"]:
                lines.append(f"- Layover: {leg['layover']}")
    return "\n\n".join(lines)


def flight_agent(state: TravelState):
    options = []
    started = monotonic()
    status = "failed"
    reason = "unexpected"
    try:
        params = search_params(state)
        if not settings.SERPAPI_API_KEY:
            raise FlightSearchError("Flight search needs SERPAPI_API_KEY in the server settings.", "missing_key")
        log.info("[flight] route=%s->%s date=%s adults=%s class=%s type=%s",
                 params["departure_id"], params["arrival_id"], params["outbound_date"],
                 params["adults"], params["travel_class"], params["type"])
        options = run_async(fetch_options(state, params))
        guidance = describe(options)
        status = "completed" if options else "empty"
        reason = "ok" if options else "no_verified_fares"
    except FlightSearchError as error:
        reason = error.reason
        guidance = str(error)
    except TimeoutError:
        reason = "timeout"
        guidance = "Flight search timed out. Please refresh flights."
    except Exception as error:
        reason = type(error).__name__
        guidance = "Flight search is unavailable. Please try again later."
    log.info("[flight] status=%s reason=%s options=%d elapsed=%.2fs",
             status, reason, len(options), monotonic() - started)
    return {"flight_results": guidance, "flight_options": options, "llm_calls": 0,
            "messages": [AIMessage(content="Flight search completed.")]}
