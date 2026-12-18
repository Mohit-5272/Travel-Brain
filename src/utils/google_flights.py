"""Resolve search inputs and turn complete Google Flights journeys into budget options."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import re

import airportsdata

from src.mcp_servers.flights import FlightSearchError, flight_search
from src.utils.flight_prices import validate_option

CABINS = {"economy": 1, "premium economy": 2, "business": 3, "first": 4}
ALIASES = {"delhi": "DEL", "new delhi": "DEL", "bengaluru": "BLR", "bangalore": "BLR",
           "mumbai": "BOM", "new york city": "NYC", "goa": "GOI,GOX",
           "bali": "DPS", "denpasar": "DPS", "bali, indonesia": "DPS"}


@lru_cache(maxsize=1)
def airports():
    return airportsdata.load("IATA"), airportsdata.load_iata_macs()


def resolve(place):
    codes, metros = airports()
    name = place.strip().casefold()
    if name.upper() in codes or name.upper() in metros:
        return name.upper()
    if name in ALIASES:
        return ALIASES[name]
    cities = [k for k, v in metros.items() if v["name"].casefold() == name]
    if len(cities) == 1:
        return cities[0]
    matches = [k for k, v in codes.items() if v["city"].casefold() == name and name]
    if len(matches) == 1:
        return matches[0]
    return None


def matches(code, requested):
    codes, metros = airports()
    return any(code == key or (key not in codes and code in metros.get(key, {}).get("airports", {}))
               for key in requested.split(","))


def search_params(state):
    origin, dest = (resolve(state.get(key, "")) for key in ("origin", "destination"))
    pricing = state.get("pricing", {})
    adults = state.get("travelers")
    if not origin or not dest or origin == dest:
        raise FlightSearchError("Please specify distinct departure and destination airports, e.g. from DEL to BOM.")
    if not adults or not 1 <= adults <= 9 or pricing.get("unsupported_passengers"):
        raise FlightSearchError("Please specify the passenger count. Flight quotes currently support 1–9 adults only.")
    try:
        start = date.fromisoformat(state.get("trip_start_date") or "")
    except ValueError:
        start = None
    if not start or start < date.today() or pricing.get("approximate_date"):
        raise FlightSearchError("Please specify the exact departure date as YYYY-MM-DD, today or later.")
    cabin = pricing.get("cabin", "economy")
    if cabin not in CABINS:
        raise FlightSearchError("Please choose economy, premium economy, business or first class.")
    params = dict(engine="google_flights", departure_id=origin, arrival_id=dest,
                  outbound_date=start.isoformat(), adults=adults, travel_class=CABINS[cabin],
                  type=2, currency="USD", hl="en", gl="us")
    if re.search(r"\brefresh\b", state.get("user_query", ""), re.I):
        params["no_cache"] = "true"
    return params


def checked_rows(data, params):
    actual = data.get("search_parameters") or {}
    for key in ("departure_id", "arrival_id", "outbound_date", "return_date",
                "currency", "adults", "travel_class", "type"):
        if str(actual.get(key)) != str(params.get(key)):
            raise FlightSearchError("Flight search parameters could not be verified. Please refresh flights.")
    rows = (data.get("best_flights") or []) + (data.get("other_flights") or [])
    if not rows:
        return [], None
    try:
        stamp = datetime.strptime(data["search_metadata"]["created_at"], "%Y-%m-%d %H:%M:%S UTC")
        stamp = stamp.replace(tzinfo=timezone.utc)
    except (KeyError, ValueError, TypeError):
        raise FlightSearchError("Flight quote time could not be verified.") from None
    if datetime.now(timezone.utc) - stamp > timedelta(hours=1):
        raise FlightSearchError("Flight quotes have expired. Please refresh flights.")
    return rows, stamp.isoformat()


def leg_for(row, params):
    origin, dest = params["departure_id"], params["arrival_id"]
    when = params["outbound_date"]
    segments = []
    for flight in row["flights"]:
        a, b = flight["departure_airport"], flight["arrival_airport"]
        cabin = flight.get("travel_class", "").lower().removesuffix(" class")
        if CABINS.get(cabin) != params["travel_class"]:
            raise ValueError
        if not all(re.fullmatch("[A-Z]{3}", place["id"]) for place in (a, b)):
            raise ValueError
        for place in (a, b):
            datetime.strptime(place["time"], "%Y-%m-%d %H:%M")
        if segments and (segments[-1]["to"] != a["id"] or segments[-1]["arrival"] > a["time"]):
            raise ValueError
        segments.append({"from": a["id"], "to": b["id"], "departure": a["time"], "arrival": b["time"],
                         "airline": flight.get("airline", ""), "number": flight.get("flight_number", ""),
                         "operator": flight.get("operated_by", ""), "minutes": flight.get("duration")})
    if not segments or not matches(segments[0]["from"], origin) or not matches(segments[-1]["to"], dest):
        raise ValueError
    if segments[0]["departure"][:10] != when:
        raise ValueError
    layovers = [f"{item['id']} ({item['duration']} min)" for item in row.get("layovers", [])
                if item.get("id") and item.get("duration")]
    return {"date": when, "segments": segments, "layover": ", ".join(layovers),
            "airline": ", ".join(dict.fromkeys(s["airline"] for s in segments)),
            "duration": f"{row['total_duration']} min" if row.get("total_duration") else ""}


def candidates(rows, params):
    seen = set()
    for row in rows:
        try:
            leg = leg_for(row, params)
            key = tuple((s["number"], s["from"], s["to"], s["departure"]) for s in leg["segments"])
            if key in seen:
                continue
            if type(row.get("price")) not in (int, float) or not 0 < row["price"] < float("inf"):
                continue
            seen.add(key)
            yield row, leg
        except (ValueError, KeyError, TypeError, AttributeError):
            continue


async def collect_options(state, params, search):
    rows, timestamp = checked_rows(await search(params), params)
    options = []
    for quote, leg in candidates(rows, params):
        if len(options) == 3:
            break
        leg.update({"from": state["origin"], "to": state["destination"]})
        record = dict(amount=quote["price"], currency="USD", travelers=params["adults"],
                      basis="party", coverage="one_way", legs=[leg],
                      cabin=state.get("pricing", {}).get("cabin", "economy"))
        option = validate_option(record, state, len(options) + 1, source="provider")
        option.update(provider="Google Flights via SerpApi", retrieved_at=timestamp)
        options.append(option)
    return options


async def fetch_options(state, params):
    try:
        async with asyncio.timeout(75), flight_search() as search:
            return await collect_options(state, params, search)
    except ExceptionGroup as errors:
        # MCP's task group can wrap an exception raised inside the session.
        cause = errors
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        if isinstance(cause, FlightSearchError):
            raise cause from None
        if getattr(getattr(cause, "response", None), "status_code", None) in (401, 403):
            raise FlightSearchError("SerpApi authentication failed. Check the server key.") from None
        raise FlightSearchError("Flight search is unavailable. Please try again later.") from None
