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
    return lambda: SimpleNamespace(invoke=lambda messages: SimpleNamespace(
        content=reply(messages[-1].content), response_metadata={}))


async def weather(city):
    return {"city": city, "condition": "Sunny", "temperature_c": 18}, {"forecast": []}


def day(prompt):
    number = re.search(r"Day (\d+) of", prompt)[1]
    city = re.search(r"Destination: ([^\n]+)", prompt)[1]
    return f"### Morning\n\n{city} walk {number}\n\n### Evening\n\nDinner"


def hotels(prompt):
    price = 80 if "cheaper" in prompt.lower() else 150
    return json.dumps({"hotels": [{"name": "Test Inn", "price_per_night_usd": price}]})


flight_agent._fetch_aviation_data = AsyncMock(return_value=([], []))
flight_agent.get_llm = model(lambda _: "Test flight $200")
weather_agent._fetch_weather_data = weather
hotel_agent.tavily_mcp_search = AsyncMock(return_value={"results": []})
hotel_agent.get_llm = model(hotels)
visa_agent.tavily_mcp_search = AsyncMock(return_value={"results": []})
visa_agent.get_llm = model(lambda _: "Synthetic entry information")
itinerary_agent.get_llm = model(day)
final_agent.get_llm = model(lambda _: "Synthetic overview")
run_agent.main()
