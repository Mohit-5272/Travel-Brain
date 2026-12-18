"""Choose research and itinerary work independently for each turn."""

import datetime
from dataclasses import dataclass
import logging
import re

from langchain_core.messages import HumanMessage, SystemMessage

from src.clients.llm import get_llm
from src.graph.state import TravelState
from src.utils.budget_input import pricing_for_turn
from src.utils.flight_prices import expired_quote, user_fare
from src.utils.hotel_rates import child_ages, hotel_prices
from src.utils.passports import ASK_PASSPORT, passport_code, read_passport

log = logging.getLogger(__name__)

ROUTER_SYSTEM_PROMPT = """Classify the latest travel request. Output only the task labels below.
Use the conversation to interpret references and missing details. Select ONLY work requested now.
A first message, a new place, changed dates or passenger count alone do not require a complete plan.
If the user supplies missing details for an earlier request, continue that same task.

new_plan = explicitly planning a whole trip or changing the whole existing trip
flight = flights, fares, flight search or airline options
hotel = accommodation search or changing hotel preference
weather = forecast or climate
visa = entry rules or travel documents
itinerary = generate or rebuild the schedule of activities
edit:N = update a specific day of an existing itinerary, N is the day number
summary = overview, budget, choosing a listed option, supplying a known fare, or general advice

Combine requested research and schedule tasks with +. Use summary or new_plan alone.
Do not include categories that are negated, already handled or mentioned just for context.
Examples:
flight for 2 people -> flight
Find flights from Delhi to Mumbai for my trip -> flight
Find somewhere cheaper to stay -> hotel
I only want flights and hotels -> flight+hotel
Check rain on day 3 -> weather
Find cheaper hotels and change day 3 -> hotel+edit:3
Build a day-by-day itinerary -> itinerary
Plan a 5-day trip to Paris from Delhi for two people -> new_plan
Plan a trip with a one-way flight, hotels, an itinerary and additional preferences -> new_plan
Use flight option 2 -> summary
"""


@dataclass(frozen=True)
class Intent:
    research: tuple[str, ...] = ()
    mode: str = "preserve"
    day: int | None = None
    full: bool = False


def _parse_intent(text: str) -> Intent | None:
    if not isinstance(text, str):
        return None
    label = text.strip().lower().strip("'\"")
    if label == "new_plan":
        return Intent(full=True)
    if label == "summary":
        return Intent()
    tasks = [part.strip() for part in label.split("+")]
    if len(set(tasks)) != len(tasks):
        return None
    mode, day = "preserve", None
    for task in tasks:
        if task in RESEARCH:
            continue
        if mode != "preserve":
            return None
        if task == "itinerary":
            mode = "rebuild"
        elif match := re.fullmatch(r"edit:([1-9]\d{0,3})", task):
            mode, day = "edit", int(match[1])
        else:
            return None
    return Intent(tuple(agent for agent in RESEARCH if agent in tasks), mode, day)


def _classify(state: TravelState) -> Intent | None:
    query = state["user_query"]
    history = [m.content for m in state.get("messages", []) if isinstance(m, HumanMessage)]
    if history and history[-1] == query:
        history.pop()
    context = {key: state.get(key) for key in (
        "origin", "destination", "travelers", "duration_days", "trip_start_date", "route"
    )}
    context["has_itinerary"] = bool(state.get("itinerary"))
    context["previous_requests"] = [str(message)[:400] for message in history[-4:]]
    try:
        response = get_llm(agent="router").invoke([
            SystemMessage(content=ROUTER_SYSTEM_PROMPT),
            HumanMessage(content=f"Previous trip context: {context}\nLatest request: {query}"),
        ])
        intent = _parse_intent(response.content)
        if intent is not None:
            return intent
        log.info("Invalid routing response. Using local rules.")
    except Exception as error:
        log.warning("Router unavailable (%s). Using local rules.", type(error).__name__)
    return None


def _extract_destination_from_query(query: str) -> str:
    """Extract destination city/country using multiple regex patterns."""
    visa = re.search(r"\b(?:visas?(?: requirements?)?|entry requirements?) (?:for|to) "
                     r"([a-z]+(?: (?!for\b|from\b|with\b|as\b|in\b|on\b|and\b)[a-z]+){0,2})", query, re.I)
    if visa and visa[1].lower() not in {"a", "an", "my", "me", "us"}:
        return visa[1] if visa[1].isupper() else visa[1].title()
    code = re.search(r"\bto\s+([A-Z]{3})\b", query)
    if code:
        return code[1]
    # Explicit lower-case destination switches such as "switch to tokyo".
    switch = re.search(
        r"\b(?:switch|change (?:the )?destination|move (?:the )?trip|trip) to "
        r"([a-z]+(?: (?!for\b|in\b|from\b|and\b|instead\b|on\b|next\b|with\b|please\b)[a-z]+)?)",
        query,
    )
    if switch and switch[1].split()[0] not in {"a", "the", "my", "include", "last", "be"}:
        return switch[1].title()
    # 1. "to <City>"
    m = re.search(r'\bto\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 2. "<City> trip"
    m = re.search(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+trip\b', query)
    if m:
        return m.group(1).strip()
    # A month in "hotels in July" is not a destination.
    query = re.sub(r"\bin\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\b", "", query)
    # 3. "in <City>"
    m = re.search(r'\bin\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 4. "visit[ing] <City>"
    m = re.search(r'\bvisit(?:ing)?\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    # 5. "plan.*<City>" — catches "Plan a trip Tokyo"
    m = re.search(r'(?i:\bplan\s+(?:a\s+)?trip\s+)([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    if m:
        return m.group(1).strip()
    return ""


def _extract_origin_from_query(query: str) -> str:
    """Extract origin city from 'from <City>' pattern."""
    m = re.search(r'\bfrom\s+([A-Z]{3}\b|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', query)
    return m.group(1).strip() if m else ""


def _extract_duration_from_query(query: str) -> int:
    """Extract number of days. Returns 0 if not found."""
    for pattern in [r'(\d+)\s*day', r'(\d+)-day', r'for\s+(\d+)\s+days']:
        m = re.search(pattern, query.lower())
        if m:
            return int(m.group(1))
    return 0


def _extract_travelers_from_query(query: str) -> int:
    """Extract traveler count. Returns 0 if not found."""
    q = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", query.lower())
    if re.search(r"\bsolo\b", q):
        return 1
    adults = re.search(r"\b(\d+)\s+(?:adults?|passengers?|travellers?)\b", q)
    if adults:
        return int(adults[1])
    for pattern in [r'(\d+)\s+people', r'(\d+)\s+traveler', r'(\d+)\s+person', r'for\s+(\d+)\b(?![,.]\d|\s*(?:days?|nights?|hours?|weeks?|dollars?|rupees?|yen|usd|inr|jpy)\b)']:
        m = re.search(pattern, q)
        if m:
            return int(m.group(1))
    return 0


def _extract_start_date_from_query(query: str) -> str:
    """Extract start date as YYYY-MM-DD. Returns empty string if not found."""
    MONTHS = {
        "january": 1, "february": 2, "march": 3, "april": 4,
        "may": 5, "june": 6, "july": 7, "august": 8,
        "september": 9, "october": 10, "november": 11, "december": 12,
    }

    # Explicit YYYY-MM-DD
    m = re.search(r'\b(\d{4}-\d{2}-\d{2})\b', query)
    if m:
        return m.group(1)

    # Month name
    m = re.search(
        r'\b(january|february|march|april|may|june|july|august|'
        r'september|october|november|december)\b',
        query.lower()
    )
    if m:
        today = datetime.date.today()
        month_num = MONTHS[m.group(1)]
        year = today.year if month_num >= today.month else today.year + 1
        return f"{year}-{month_num:02d}-01"

    return ""


# ── Main router function ──────────────────────────────────────────────────────

RESEARCH = {
    "flight": r"\b(flights?|airlines?|airports?|layovers?|connecting|departures?|arrivals?|fly|flying|airfare)\b",
    "hotel": r"\b(hotels?|accommodations?|hostels?|resorts?|airbnb|property|place to sleep|somewhere to stay|lodging|cheaper stays?)\b",
    "weather": r"\b(weather|rain|climate|temperatures?|seasons?|forecasts?|conditions|what to pack)\b",
    "visa": r"\b(visas?|passports?|entry requirements?|immigration|border|documents?)\b",
}


def active_agents(plan):
    agents = list(plan["research_agents"])
    if plan["itinerary_mode"] != "preserve":
        agents.append("itinerary")
    return agents + ["final"]


def _fallback(q: str, research: list[str], changed: bool, has_itinerary: bool,
              choice, custom) -> Intent:
    """Resolve ambiguous requests locally only when the model is unavailable."""
    day = re.search(r"\bday\s*(\d+)\b", q)
    target = None
    whole_trip = re.search(
        r"\b(?:plan|organize|build|create)\b.{0,35}\b(?:trip|vacation|holiday)\b"
        r"|\b(?:extend|shorten|resize|move) (?:my |the )?trip\b|\bswitch to\b", q
    )
    if whole_trip and (changed or not has_itinerary):
        return Intent(full=True)
    action = r"(?:change|edit|update|replace|redo|revise|replan|rewrite|modify|regenerate|rebuild)"
    edit_day = re.search(rf"\b{action}\s+(?:my |the )?day\s*\d+", q)
    edit_plan = re.search(rf"\b{action}\s+(?:(?:my|the|entire|full) )*(?:itinerary|day plan|schedule)\b", q)
    keep_plan = re.search(r"\b(?:keep|preserve|leave|without changing|don't change|do not change) (?:the |my )?itinerary\b", q)
    activity = re.search(r"\b(activities|activity|museums?|adventure|things to do|attractions?|sightseeing|tour|landmark)\b", q)
    explicit = re.search(r"\b(itinerary|day plan|schedule)\b", q)
    summary = re.search(r"\b(packing list|insurance|tips|summary|summarize|overview|total cost|grand total|budget)\b", q)
    if (changed or not has_itinerary) and not (
        research or summary or explicit or activity or choice or custom or edit_day
    ):
        return Intent(full=True)
    if keep_plan:
        return Intent(tuple(research))
    mode = "preserve"
    if day and (edit_day or edit_plan or activity or not (research or summary)):
        mode = "edit"
        target = int(day[1])
    elif edit_plan or (not summary and (activity or (explicit and not research))):
        mode = "rebuild"
    elif not research and not summary and re.search(r"\b(morning|afternoon|evening)\b", q):
        mode = "rebuild"
    return Intent(tuple(research), mode, target)


def router_agent(state: TravelState) -> dict:
    intent = _classify(state)
    # The builder puts trip fields first. A date or place in the preferences
    # (e.g. a day trip) must not replace the chosen departure or destination.
    passport, cleaned = read_passport(state["user_query"])
    query = cleaned.partition("Additional details:")[0].strip()
    if passport is None and state.get("visa_results") == ASK_PASSPORT:
        reply = passport_code(query)
        if query.lower() in {"no", "none", "unknown", "korea", "congo", "congolese", "korean", "n/a"}:
            passport, query = "", ""
        elif reply:
            passport, query = reply, ""
    if passport is not None and not query:
        intent = Intent(("visa",))
    q = query.lower()
    research = (list(intent.research) if intent is not None else
                [name for name, pattern in RESEARCH.items() if re.search(pattern, q)])
    day = re.search(r"\bday\s*(\d+)\b", q)
    previous_dest = state.get("destination", "")
    # A place to visit on one day is not a new trip destination.
    switch = re.search(r"\b(?:switch to|change (?:the )?destination|trip to|move (?:the )?trip)\b", q)
    dest = previous_dest
    route_query = re.sub(r"\b(?:switch|change|upgrade) to (?:premium economy|business|first|economy)(?: class)?\b",
                         "", query, flags=re.I)
    if not day or switch or not previous_dest:
        dest = _extract_destination_from_query(route_query) or previous_dest
    origin = _extract_origin_from_query(query) or state.get("origin", "")
    route = re.search(r"\bfrom ([a-z]+(?: [a-z]+)?) to ([a-z]+(?: (?!for\b|on\b|in\b|with\b|and\b|next\b|return\b)[a-z]+)?)", route_query, re.I)
    if route:
        origin, dest = (place if place.isupper() else place.title() for place in route.groups())
    duration = state.get("duration_days", 0)
    start = state.get("trip_start_date", "")
    # A forecast window does not resize the trip.
    trip_change = re.search(r"\b(extend|shorten|resize|trip|vacation|travel dates|start date|make it|stay for)\b", q)
    date_input = ""
    stay_length = 0
    if not research or trip_change or "flight" in research or "hotel" in research or not state.get("itinerary") or dest.casefold() != previous_dest.casefold():
        nights = re.search(r"\b(\d+)[ -]+nights?\b", q)
        stay_length = _extract_duration_from_query(query) or (int(nights[1]) + 1 if nights else 0)
        duration = stay_length or duration
        date_input = _extract_start_date_from_query(query)
        start = date_input or start
    travelers = _extract_travelers_from_query(query) or state.get("travelers", 0)
    new_destination = dest.casefold() != previous_dest.casefold()
    pricing = pricing_for_turn(state, reset=new_destination)
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", query)
    if date_input:
        pricing["approximate_date"] = not dates
        try:
            outbound = datetime.date.fromisoformat(start)
            if len(dates) == 2:
                span = (datetime.date.fromisoformat(dates[1]) - outbound).days + 1
                if not 1 <= span <= 365:
                    pricing["approximate_date"] = True
                else:
                    duration = span
                    stay_length = span
            elif len(dates) > 2:
                pricing["approximate_date"] = True
        except ValueError:
            start = ""
            pricing["approximate_date"] = True
    # The itinerary can later supply a default duration. Do not treat it as a booked stay.
    if not duration:
        pricing["unknown_stay"] = True
    elif stay_length:
        pricing.pop("unknown_stay", None)
    if re.search(r"\b(children|child|kids?|infants?|babies|baby)\b", q):
        pricing["unsupported_passengers"] = True
        pricing["hotel_child_ages"] = child_ages(query)
    elif re.search(r"\b\d+\s+adults?\b", q):
        pricing.pop("unsupported_passengers", None)
        pricing.pop("hotel_child_ages", None)
    previous_pricing = state.get("pricing", {})
    fare_changed = any(pricing.get(k) != previous_pricing.get(k)
                       for k in ("coverage", "cabin", "unsupported_passengers", "approximate_date"))
    stale = any(expired_quote(option) for option in state.get("flight_options", []))
    if stale:
        pricing.pop("flight_id", None)
    if intent is None and fare_changed and "flight" not in research and "hotel" not in research:
        research.append("flight")
    plan = {
        "llm_calls": 1, "pricing": pricing,
        "origin": origin,
        "destination": dest, "duration_days": duration, "travelers": travelers,
        "trip_start_date": start, "itinerary_warning": "", "target_day": None,
    }
    changed = (new_destination
               or plan["origin"] != state.get("origin", "")
               or travelers != state.get("travelers", 0)
               or duration != state.get("duration_days", 0)
               or start != state.get("trip_start_date", ""))
    if passport is not None:
        plan["passport_country"] = passport
        if passport != state.get("passport_country") or not passport:
            plan["visa_results"] = ""

    choice = re.search(r"\b(?:use|select|choose|pick)\s+(?:flight|hotel)(?: option)?\s*#?(\d+)\b", q)
    if changed or fare_changed or ("flight" in research and not choice):
        pricing.pop("flight_id", None)
    stay_changed = (travelers != state.get("travelers", 0) or duration != state.get("duration_days", 0)
                    or start != state.get("trip_start_date", "")
                    or pricing.get("hotel_child_ages") != previous_pricing.get("hotel_child_ages"))
    if stay_changed and "hotel" not in research:
        plan["hotel_results"] = ""
    if changed or stay_changed or ("hotel" in research and not choice):
        pricing.pop("hotel_id", None)
    if choice and stale and "flight" in choice[0]:
        if "flight" not in research:
            research.append("flight")
        pricing["selection_warning"] = "Previous flight options expired. Choose from the refreshed fares."
    elif choice and not changed and not (fare_changed and "flight" in choice[0]):
        kind = "flight" if "flight" in choice[0] else "hotel"
        if kind == "flight":
            available = {fare["id"] for fare in state.get("flight_options", [])
                         if fare["coverage"] == pricing.get("coverage", "return")
                         and (not pricing.get("cabin") or pricing["cabin"] == fare["cabin"])}
        else:
            available = hotel_prices(state.get("hotel_results"))
        if choice[1] in available:
            pricing[kind + "_id"] = choice[1]
        else:
            pricing["selection_warning"] = f"That {kind} option is unavailable. Choose a listed, priced option."
        research = [name for name in research if name != kind]
    custom = user_fare(query, plan)
    if custom:
        plan.update(flight_options=[custom], flight_results="Using your supplied fare.")
        pricing["coverage"] = custom["coverage"]
        pricing["flight_id"] = "1"
        research = [name for name in research if name != "flight"]

    def full_plan():
        if not custom:
            pricing["coverage"] = "one_way"
        agents = [name for name in RESEARCH if name != "flight" or not custom]
        return {"flight_options": [], **plan, "route": "new_plan", "research_agents": agents,
                "itinerary_mode": "rebuild", "itinerary": "",
                **{name + "_results": "" for name in agents}}

    if intent is None:
        intent = _fallback(q, research, changed, bool(state.get("itinerary")), choice, custom)
    if intent.full:
        return full_plan()
    mode = intent.mode
    plan["target_day"] = intent.day
    if new_destination:
        # Never attach the old destination's research to a scoped search.
        plan.update(flight_options=[custom] if custom else [], itinerary="")
        for name in RESEARCH:
            if name != "flight" or not custom:
                plan[name + "_results"] = ""
    elif changed and not custom and "flight" not in research:
        plan.update(flight_options=[], flight_results="")

    if "flight" in research:
        pricing["coverage"] = "one_way"
        pricing.pop("flight_id", None)
    route = "+".join(research) or ("summary" if mode == "preserve" else "itinerary")
    return {**plan, "route": route, "research_agents": research, "itinerary_mode": mode}
