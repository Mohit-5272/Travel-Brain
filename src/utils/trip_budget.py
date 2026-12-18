"""One calculation for planning, saved results, the UI and Markdown exports."""
from datetime import date
from decimal import Decimal, ROUND_DOWN

from src.utils.flight_prices import select_flight
from src.utils.budget_input import exchange_rates
from src.utils.hotel_rates import hotel_quotes, requests_cheaper_hotels
from src.utils.money import CENT, amount, cents, usd

BUFFER = Decimal("0.15")
DAILY = {"activities": 50, "meals": 40, "transport": 20}


def _json_numbers(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {key: _json_numbers(v) for key, v in value.items()}
    if isinstance(value, list):
        return [_json_numbers(v) for v in value]
    return value


def calculate(state, rates, today):
    days = state.get("duration_days") or 3
    travelers = state.get("travelers") or 2
    nights = max(days - 1, 1)
    pricing = state.get("pricing", {})
    notes = []
    missing = []
    conversions = []
    if pricing.get("selection_warning"):
        notes.append(pricing["selection_warning"])
    if pricing.get("question"):
        notes.append(pricing["question"])
        missing.append("budget clarification")

    def limit(key):
        item = pricing.get(key)
        if not item:
            return None
        try:
            raw = amount(item["amount"], item["currency"])
            total, fx = usd(raw * (travelers if item["scope"] == "per_person" else 1),
                            item["currency"], rates, today)
            if fx:
                conversions.append(fx)
            return total
        except ValueError:
            missing.append(key)
            notes.append(f"Provide a current rate for the {item['currency']} limit.")
            return None

    cap = limit("cap")
    ceiling = (cap / (1 + BUFFER)).quantize(CENT, rounding=ROUND_DOWN) if cap is not None else None
    flight_cap, hotel_cap = limit("flight_cap"), limit("hotel_cap")
    flight, reason = select_flight(state, rates, today, flight_cap)
    if not flight:
        missing.append("flights")
        notes.append(reason)
    elif flight["fx"]:
        conversions.append(flight["fx"])
    low = flight["low_usd"] if flight else Decimal(0)
    high = flight["high_usd"] if flight else Decimal(0)
    if flight_cap is not None and high > flight_cap:
        notes.append(f"Flight cost may exceed the flight limit of {money(flight_cap)}.")

    daily = {k: Decimal(v * days * travelers) for k, v in DAILY.items()}
    flexible = sum(daily.values())
    prices, stay_totals = hotel_quotes(state.get("hotel_results", ""), nights)
    cheapest = state.get("use_cheapest_hotel", False)
    if "hotel" in state.get("research_agents", []):
        cheapest = requests_cheaper_hotels(state["user_query"])
    hotel_id = pricing.get("hotel_id")
    if hotel_id and hotel_id not in prices:
        prices = {}
    if not prices:
        missing.append("hotels")
        nightly = Decimal(100)
        basis = "No usable nightly prices were available. The budget assumes"
    elif hotel_id:
        nightly = prices[hotel_id]
        basis = "Selected hotel rate"
    else:
        nightly = cents(sum(prices.values()) / len(prices))
        basis = "Average nightly rate found"
        # Independent options: the lowest eligible fare and nightly rate minimize the combined cost.
        if (cheapest or (hotel_cap is not None and nightly > hotel_cap)
                or (ceiling is not None and high + flexible + nightly * nights > ceiling)):
            hotel_id = min(prices, key=prices.get)
            nightly = prices[hotel_id]
            basis = "Lowest nightly rate found"
    if hotel_cap is not None and nightly > hotel_cap:
        notes.append(f"Hotel estimate exceeds the nightly limit of {money(hotel_cap)}.")
    hotel_total = nightly * nights
    if hotel_id in stay_totals:
        hotel_total = stay_totals[hotel_id]
        basis += " from Google Hotels (rounded)"
    elif prices and not hotel_id and len(stay_totals) == len(prices):
        hotel_total = cents(sum(stay_totals.values()) / len(stay_totals))
        basis = "Average Google Hotels rate (rounded)"
    base = flexible + hotel_total

    def totals(fare):
        subtotal = base + fare
        buffer = cents(subtotal * BUFFER)
        return {"subtotal": subtotal, "buffer": buffer, "total": subtotal + buffer}

    minimum, maximum = totals(low), totals(high)
    allowance = ceiling - base if ceiling is not None else None
    shortfall = max(Decimal(0), minimum["total"] - cap) if cap is not None else None
    if missing:
        status = "incomplete"
    elif cap is None:
        status = "no_cap"
    elif shortfall:
        status = "over"
    elif maximum["total"] > cap:
        status = "crosses_cap"
    else:
        status = "within"
    if shortfall or status == "crosses_cap":
        notes.append("Consider different dates, fewer nights or less expensive accommodation.")
    return _json_numbers({
        "days": days, "nights": nights, "travelers": travelers, "currency": "USD",
        "cap": pricing.get("cap"), "cap_usd": cap, "status": status, "missing": missing,
        "notes": notes, "rates": conversions, "flight": flight, "flight_reason": reason,
        "flight_allowance": allowance, "flights_total_usd": high if flight else None,
        "hotel_id": hotel_id, "cheapest": cheapest, "hotel_basis": basis,
        "hotel_nightly_usd": nightly, "hotels_total_usd": hotel_total, "daily": daily,
        "minimum": minimum, "maximum": maximum, "shortfall": shortfall,
        "remaining": cap - maximum["total"] if cap is not None else None,
        "flexible_target": max(Decimal(0), ceiling - high - hotel_total)
                           if ceiling is not None and flight else None,
        "grand_total_usd": maximum["total"] if flight else None,
        "buffer_15_percent_usd": maximum["buffer"],
    })


def turn_budget(state):
    return calculate(state, exchange_rates(state.get("pricing", {})), date.today())


def compute_budget(flight_results, hotel_results, days, travelers, *, cheapest_hotel=False):
    """Legacy callers have no validated fare. Never infer prices from the prose."""
    return calculate(dict(hotel_results=hotel_results, duration_days=days, travelers=travelers,
                          use_cheapest_hotel=cheapest_hotel), {}, date.today())


def money(value):
    return f"${value:,.2f}"


def interval(low, high):
    return money(low) if low == high else f"{money(low)} to {money(high)}"


def flight_label(fare):
    return interval(fare["low_usd"], fare["high_usd"]) if fare else "Unavailable"


def render_budget(b):
    flight = b["flight"]
    lo, hi = b["minimum"], b["maximum"]
    flight_row = "Flights (one-way only)" if flight and flight["coverage"] == "one_way" else "Flights"
    label = "Grand Total" if flight else "Estimated costs excluding flights"
    rows = [
        (flight_row, flight_label(flight)),
        (f"Hotels ({b['nights']} nights)", money(b["hotels_total_usd"])),
        ("Activities", money(b["daily"]["activities"])),
        ("Meals", money(b["daily"]["meals"])),
        ("Local Transport", money(b["daily"]["transport"])),
        ("Subtotal", interval(lo["subtotal"], hi["subtotal"])),
        ("Buffer (15%)", interval(lo["buffer"], hi["buffer"])),
        (f"**{label}**", f"**{interval(lo['total'], hi['total'])}**"),
    ]
    lines = [f"## Estimated Budget (for {b['travelers']} travelers)", "",
             "| Category | Amount |", "|----------|--------|"]
    lines.extend(f"| {key} | {value} |" for key, value in rows)
    lines += ["", f"{b['hotel_basis']} {money(b['hotel_nightly_usd'])} per night for {b['nights']} nights.",
              "", "Daily estimates per traveler are $50 for activities, $40 for meals and $20 for local transport."]
    if flight:
        raw = flight["amount"] + (" to " + flight["high"] if flight["amount"] != flight["high"] else "")
        basis = "per person" if flight["basis"] == "per_person" else "for the group"
        source = {"estimate": "Model estimate, not a live quote", "provider": "Provider quote", "user": "Your fare"}[flight["source"]]
        lines += ["", f"{source}. Option {flight['id']} costs {flight['currency']} {raw} {basis}. {b['flight_reason']}."]
        if flight.get("provider"):
            lines.append(f"{flight['provider']} snapshot from {flight['retrieved_at']}. Refresh flights before booking.")
    if b["cap"]:
        original = b["cap"]
        scope = "per person" if original["scope"] == "per_person" else "for the group"
        lines += ["", f"Requested budget of {original['currency']} {original['amount']} {scope}."]
    if b["cap_usd"] is not None:
        lines += ["", f"**Trip budget {money(b['cap_usd'])}**"]
        if b["shortfall"]:
            lines.append(f"Over budget by at least {money(b['shortfall'])}.")
        elif b["status"] == "crosses_cap":
            lines.append(f"The range crosses the budget by up to {money(-b['remaining'])}.")
        elif b["status"] == "within":
            lines.append(f"Within budget with {money(b['remaining'])} left at the high estimate.")
        if b["flight_allowance"] >= 0:
            lines += ["", f"Flight allowance for the party after reserving the buffer is {money(b['flight_allowance'])}."]
        else:
            lines += ["", "Non-flight estimates already exceed the budget including the buffer."]
    if b["missing"]:
        lines += ["", "**Pricing incomplete. The full trip cost is unconfirmed.**"]
    for rate in b["rates"]:
        lines += ["", f"Exchange rate from {rate['source']} on {rate['date']}, 1 USD = {rate['per_usd']} {rate['currency']}."]
    for note in b["notes"]:
        lines += ["", note]
    return "\n".join(lines)
