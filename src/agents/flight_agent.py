"""Turns the user query into concrete flight guidance using AviationStack MCP.

Optimization: list_airports and list_airlines are fetched concurrently with
asyncio.gather() instead of two sequential asyncio.run() calls.
"""

import asyncio
import logging

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import FLIGHT_AGENT_PROMPT, FLIGHT_SYSTEM_PROMPT
from src.clients.llm import get_llm
from src.utils.flight_prices import parse_flights
from src.utils.budget_input import research_constraints
from src.config.settings import (
    AIRLINE_DATA_CHAR_LIMIT,
    AIRPORT_DATA_CHAR_LIMIT,
)
from src.graph.state import TravelState
from src.mcp_servers.local import aviation_mcp_call
from src.utils.async_utils import bump_llm_calls, truncate

log = logging.getLogger(__name__)


async def _fetch_aviation_data():
    """Fetch airports and airlines concurrently — saves ~5-8s vs sequential."""
    airports, airlines = await asyncio.gather(
        aviation_mcp_call("list_airports"),
        aviation_mcp_call("list_airlines"),
    )
    return airports, airlines


def flight_agent(state: TravelState):
    log.debug("Inside flight_agent")

    query = (f"{state['user_query']}\nOrigin: {state.get('origin', '')}"
             f"\nDestination: {state.get('destination', '')}\nStart: {state.get('trip_start_date', '')}"
             f"\nDays: {state.get('duration_days', 0)}\nConstraints: {research_constraints(state)}")
    options = []

    try:
        airports, airlines = asyncio.run(_fetch_aviation_data())

        log.debug("AIRPORTS: %s", airports)
        log.debug("AIRLINES: %s", airlines)

        airports_str = str(airports)
        if "function_access_restricted" in airports_str or '"ok": false' in airports_str:
            airport_data = (
                "Live airport database lookup unavailable on current API plan. "
                "Please determine the most likely international and regional airports "
                "based on standard travel routes."
            )
        else:
            airport_data = truncate(airports, AIRPORT_DATA_CHAR_LIMIT)

        airlines_str = str(airlines)
        if "function_access_restricted" in airlines_str or '"ok": false' in airlines_str:
            airline_data = (
                "Live airline database lookup unavailable on current API plan. "
                "Please suggest major and budget carriers that typically fly this route."
            )
        else:
            airline_data = truncate(airlines, AIRLINE_DATA_CHAR_LIMIT)

        prompt = FLIGHT_AGENT_PROMPT.format(
            query=query,
            airport_data=airport_data,
            airline_data=airline_data,
        )

        response = get_llm().invoke([
            SystemMessage(content=FLIGHT_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])

        flight_data, options = parse_flights(response.content, state)

    except Exception as e:
        flight_data = "Flight information unavailable."

    return {
        "flight_results": flight_data,
        "flight_options": options,
        "messages": [AIMessage(content="Flight recommendations generated")],
        "llm_calls": bump_llm_calls(state),
    }
