"""Provider substitutes for the isolated HTTP integration test only."""
import json
import os
from pathlib import Path
import re
import sys
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
url = urlparse(os.environ["DATABASE_URL"])
if url.hostname not in {"127.0.0.1", "localhost"} or not url.path.startswith("/travel_test_"):
    raise RuntimeError("Expected a disposable local test database")

def local_only(event, args):
    if event == "subprocess.Popen":
        raise RuntimeError("Provider subprocess forbidden in staging")
    if event in {"socket.getaddrinfo", "socket.connect"}:
        host = args[0] if event == "socket.getaddrinfo" else args[1][0]
        if host not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("External provider forbidden in staging")


sys.addaudithook(local_only)
import run_agent

flight_agent, weather_agent, visa_agent, hotel_agent, itinerary_agent, final_agent = (
    import_module(f"src.agents.{name}_agent")
    for name in ("flight", "weather", "visa", "hotel", "itinerary", "final")
)


def model(reply):
    return lambda **kwargs: SimpleNamespace(invoke=lambda messages: SimpleNamespace(
        content=reply(messages[-1].content), response_metadata={}))


async def weather(city):
    return {"city": city, "condition": "Sunny", "temperature_c": 18}, {"forecast": []}


def day(prompt):
    number = re.search(r"Day (\d+) of", prompt)[1]
    city = re.search(r"Destination: ([^\n]+)", prompt)[1]
    return f"### Morning\n\n{city} walk {number}\n\n### Evening\n\nDinner"


def hotels(prompt):
    prices = ["$80", "USD 120/night"] if "cheaper" in prompt.lower() else [150]
    if "japan" in prompt.lower():
        prices = ["$50", "USD 70/night"] if "cheaper" in prompt.lower() else [93]
    return json.dumps({"hotels": [
        {"name": name, "price_per_night_usd": price}
        for name, price in zip(["Test Inn", "Other Inn"], prices)
    ]})


# The legacy budget scenario uses synthetic fares without live dates or airports.
from src.utils.flight_prices import validate_option
from src.graph import graph


def fixture_flights(state):
    if state["destination"] != "Japan":
        return {"flight_results": "Test flight $200", "flight_options": []}
    options = [validate_option({
        "currency": "USD", "amount": price, "coverage": "one_way", "basis": "per_person",
        "legs": [{"from": "Delhi", "to": "Japan"}]
    }, state, index, source="provider") for index, price in enumerate((400, 12570), 1)]
    return {"flight_results": "Synthetic fares", "flight_options": options}


graph.flight_agent = fixture_flights
import_module("src.agents.router_agent").get_llm = lambda **kwargs: model(lambda _: "invalid")()
weather_agent._fetch_weather_data = weather
hotel_agent.tavily_mcp_search = AsyncMock(return_value={"results": []})
hotel_agent.google_hotels_search = AsyncMock(return_value=[])
hotel_agent.get_llm = model(hotels)
visa_agent.google_visa_search = AsyncMock(return_value=["Source: https://example.org\nSynthetic entry information"])
visa_agent.get_llm = model(lambda _: "Synthetic entry information")
async def itinerary_reply(messages, **kwargs):
    return SimpleNamespace(content=day(messages[-1].content))


itinerary_agent.get_llm = lambda **kwargs: SimpleNamespace(ainvoke=itinerary_reply)
final_agent.get_llm = model(lambda _: "Synthetic overview")
run_agent.main()
