"""A fare covers one journey. Alternatives and fee descriptions never enter the sum."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import re

from src.utils.money import MONEY, amount, read_money, usd


def user_fare(query, state):
    """Accept an explicit, scoped price, never a ceiling or price in advice."""
    match = re.search(r"\b(?:my |our )?(round[ -]trip|return|one[ -]way) (?:flights?|fare|tickets?) (?:costs?|is|are|was|were)\s+", query, re.I)
    if not match:
        return None
    price = MONEY.match(query, match.end())
    if not price:
        return None
    scope = re.match(r"\s*(per person|each|total|for everyone|for the group)\b", query[price.end():], re.I)
    if not scope:
        return None
    a, b = state["origin"], state["destination"]
    legs = [{"from": a, "to": b}]
    if not match[1].lower().startswith("one"):
        legs.append({"from": b, "to": a})
    try:
        return validate_option({
            **read_money(price), "coverage": "return" if len(legs) == 2 else "one_way",
            "basis": "per_person" if scope[1].lower() in ("each", "per person") else "party",
            "travelers": state.get("travelers") or 2, "legs": legs,
            "cabin": state["pricing"].get("cabin"),
        }, state, 1, "user")
    except (ValueError, OverflowError):
        return None


def _price(row, currency):
    low = amount(row["amount"], currency)
    high = amount(row.get("high") if row.get("high") is not None else low, currency)
    if high < low:
        raise ValueError("Reversed fare range")
    return low, high


def validate_option(row, state, index, source="estimate"):
    """Validate one candidate independently. Provenance comes from the caller."""
    if not isinstance(row, dict) or source not in {"estimate", "provider", "user"}:
        raise ValueError
    currency = row["currency"].upper()
    coverage, basis = row["coverage"], row["basis"]
    if basis not in {"party", "per_person"} or coverage not in {"return", "one_way"}:
        raise ValueError
    travelers = state.get("travelers") or 2
    if (basis == "party" or "travelers" in row) and row.get("travelers") != travelers:
        raise ValueError
    origin, dest = state.get("origin", ""), state.get("destination", "")
    if not origin or not dest or origin.casefold() == dest.casefold():
        raise ValueError
    start = state.get("trip_start_date")
    end = (date.fromisoformat(start) + timedelta(days=(state.get("duration_days") or 3) - 1)).isoformat() if start else None
    routes = [(origin, dest, start)]
    if coverage == "return":
        routes.append((dest, origin, end))
    legs = row["legs"]
    if not isinstance(legs, list) or len(legs) != len(routes):
        raise ValueError
    normalized = []
    low = high = Decimal(0)
    for leg, (a, b, when) in zip(legs, routes):
        if leg["from"].casefold() != a.casefold() or leg["to"].casefold() != b.casefold():
            raise ValueError
        if leg.get("date") and (not when or leg["date"] != when):
            raise ValueError
        if row.get("amount") is None:
            if leg.get("currency", currency) != currency or leg.get("basis", basis) != basis:
                raise ValueError
            leg_low, leg_high = _price(leg, currency)
            low += leg_low
            high += leg_high
        normalized.append({"from": a, "to": b, "date": when, "airline": str(leg.get("airline") or "")[:80],
                           "duration": str(leg.get("duration") or "")[:40]})
        if source == "provider" and leg.get("segments"):
            normalized[-1].update(segments=leg["segments"], layover=leg.get("layover", ""))
    if row.get("amount") is not None:
        low, high = _price(row, currency)
    return {"id": str(index), "source": source, "coverage": coverage, "basis": basis,
            "currency": currency, "amount": str(low), "high": str(high), "legs": normalized,
            "cabin": str(row.get("cabin") or "unspecified").lower(),
            "travelers": travelers, "included_charges": str(row.get("included_charges") or "unknown")[:150]}


def parse_flights(content, state):
    text = content.strip()
    try:
        data = json.loads(re.sub(r"^```(?:json)?\s*|```$", "", text))
    except ValueError:
        return (text if not text.startswith("{") else "Flight pricing unavailable."), []
    if not isinstance(data, dict):
        return "Flight pricing unavailable.", []
    options = []
    rows = data.get("options")
    if isinstance(rows, list):
        for i, row in enumerate(rows[:10], 1):
            try:
                options.append(validate_option(row, state, i))
            except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
                continue
    guidance = data.get("guidance")
    return (guidance if isinstance(guidance, str) else "Flight guidance unavailable."), options


def expired_quote(option):
    if not option.get("provider"):
        return False
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(option["retrieved_at"])
        return age > timedelta(hours=1)
    except (KeyError, ValueError, TypeError):
        return True


def select_flight(state, rates, today, flight_cap):
    pricing = state.get("pricing", {})
    travelers = state.get("travelers") or 2
    candidates = []
    # Respect saved or manually entered fares. All new provider searches are outbound only.
    existing = state.get("flight_options") or []
    coverage = pricing.get("coverage") or (existing[0]["coverage"] if existing else "one_way")
    journey = "one-way" if coverage == "one_way" else "return"
    missing = f"No complete fare available. Provide an origin and a {journey} fare or refresh flights."
    for option in state.get("flight_options", []):
        if expired_quote(option):
            missing = "Flight snapshot expired. Refresh flights to update the budget."
            continue
        if option["coverage"] != coverage or option["travelers"] != travelers:
            continue
        if pricing.get("cabin") and pricing["cabin"] != option["cabin"]:
            continue
        if pricing.get("flight_id") and pricing["flight_id"] != option["id"]:
            continue
        count = travelers if option["basis"] == "per_person" else 1
        try:
            low, fx = usd(Decimal(option["amount"]) * count, option["currency"], rates, today)
            high, _ = usd(Decimal(option["high"]) * count, option["currency"], rates, today)
        except ValueError:
            missing = f"A current {option['currency']} exchange rate is required for flights."
            continue
        if low <= 0:
            continue
        candidates.append({**option, "low_usd": low, "high_usd": high, "fx": fx})
    if not candidates:
        return None, missing
    selected = min(candidates, key=lambda o: (
        flight_cap is not None and o["high_usd"] > flight_cap,
        o["source"] == "estimate", o["high_usd"], o["low_usd"]))
    reason = "Your selected flight" if pricing.get("flight_id") else "Lowest upper price among suitable fares of the preferred source"
    return selected, reason
