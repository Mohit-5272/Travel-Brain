"""Normalize nightly USD amounts from hotel search and older checkpoints."""
import hashlib
import json
import math
import re
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlsplit

from src.utils.money import cents


_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
_USD = rf"(?:USD\s*\$?|US\$|\$)\s*{_AMOUNT}|{_AMOUNT}\s*USD"
_NIGHT = r"(?:/\s*|per\s+|a\s+)night\b"
_SNIPPET = re.compile(rf"(?<![\w.,$-])({_USD})\s*{_NIGHT}", re.I)


def requests_cheaper_hotels(query):
    lodging = r"(?:hotels?|hostels?|stays?|accommodations?|lodging|rooms?|resorts?|airbnb)"
    low = r"(?:cheap(?:er|est)?|least expensive|less expensive|lower[- ]priced|lowest[- ]priced|more affordable|budget)"
    return bool(re.search(
        rf"\b{low}\s+(?:\w+\s+)?{lodging}\b|\b{lodging}\s+(?:(?:that are|are|for|at|the)\s+)*{low}\b",
        query, re.I,
    ))


def nightly_usd(value):
    if isinstance(value, str):
        match = re.fullmatch(rf"\s*({_USD}|{_AMOUNT})\s*(?:{_NIGHT})?\s*", value, re.I)
        if not match:
            return None
        value = re.search(_AMOUNT, match[1])[0].replace(",", "")
    elif type(value) not in (int, float):
        return None
    try:
        price = float(value)
    except (OverflowError, ValueError):
        return None
    return price if math.isfinite(price) and price > 0 else None


def snippet_rate(text):
    """A dollar amount in a search snippet may be a package total."""
    match = _SNIPPET.search(text)
    return nightly_usd(match[1]) if match else None


def child_ages(query):
    """Require an explicit adult count and an age for each child."""
    if not re.search(r"\b\d+\s+adults?\b", query, re.I):
        return None
    match = re.search(
        r"\b(\d+)\s+(?:children|child|kids?)\s*(?:\(\s*)?(?:aged?|ages?)\s*"
        r"(\d{1,2}\b(?:\s*(?:,|and|&)\s*\d{1,2}\b)*)", query, re.I)
    if match:
        ages = [int(n) for n in re.findall(r"\d+", match[2])]
        if len(ages) == int(match[1]) and all(1 <= age <= 17 for age in ages):
            return ages
    return None


def hotel_search_params(state):
    """Use the same number of nights as the trip budget, without its estimates."""
    place = (state.get("destination") or "").strip()
    pricing = state.get("pricing") or {}
    adults, days = state.get("travelers"), state.get("duration_days")
    if not place or pricing.get("approximate_date") or pricing.get("unknown_stay"):
        return None
    if type(adults) is not int or adults < 1 or type(days) is not int or days < 2:
        return None
    try:
        start = date.fromisoformat(state.get("trip_start_date") or "")
        end = start + timedelta(days=days - 1)
    except (ValueError, TypeError, OverflowError):
        return None
    if start < date.today():
        return None
    params = dict(engine="google_hotels", q=f"Hotels in {place}", currency="USD",
                  check_in_date=start.isoformat(), check_out_date=end.isoformat(),
                  adults=adults, hl="en", gl="us")
    if pricing.get("unsupported_passengers"):
        ages = pricing.get("hotel_child_ages")
        if not ages:
            return None
        params.update(children=len(ages), children_ages=",".join(map(str, ages)))
    if requests_cheaper_hotels(state.get("user_query", "")):
        params["sort_by"] = 3
    cap = pricing.get("hotel_cap") or {}
    if cap.get("currency") == "USD" and cap.get("scope") == "party":
        limit = nightly_usd(cap.get("amount"))
        if limit and limit >= 1:
            params["max_price"] = int(limit)
    return params


def _google_rate(rate):
    if not isinstance(rate, dict) or rate.get("currency", "USD") != "USD":
        return None
    if re.search(r"per (?:person|guest)|package", str(rate), re.I):
        return None
    value = rate.get("extracted_after_taxes_fees", rate.get("extracted_lowest"))
    price = nightly_usd(value)
    return price if price and 0.005 <= price < 10**12 else None


def google_hotel_records(data, params):
    """Map only verified Google Hotels results. Never derive nightly prices from totals."""
    actual = data.get("search_parameters") or {}
    for key in ("engine", "q", "currency", "check_in_date", "check_out_date", "adults"):
        if str(actual.get(key)) != str(params[key]):
            return []
    if actual["currency"] != "USD" or str(actual.get("children", 0)) != str(params.get("children", 0)):
        return []
    if params.get("children") and str(actual.get("children_ages")) != params["children_ages"]:
        return []

    hotels, seen = [], set()
    for prop in data.get("properties") or []:
        if not isinstance(prop, dict) or not isinstance(prop.get("name"), str):
            continue
        name = prop["name"].strip()
        city = prop.get("address") or params["q"].removeprefix("Hotels in ")
        identity = prop.get("property_token") or f"{name}|{city}"
        key = hashlib.sha256(str(identity).encode()).hexdigest()[:20]
        if not name or key in seen:
            continue
        seen.add(key)
        rating = prop.get("overall_rating")
        amenities = [a for a in (prop.get("amenities") or []) if isinstance(a, str)]
        url = prop.get("link") or ""
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            url = ""
        try:
            if urlsplit(url).hostname in (None, "serpapi.com", "www.serpapi.com"):
                url = ""
        except ValueError:
            url = ""
        usd = prop.get("currency", "USD") == "USD"
        hotels.append({
            "property_id": key, "name": name, "city": city, "url": url,
            "provider": "Google Hotels", "check_in": params["check_in_date"],
            "check_out": params["check_out_date"],
            "price_per_night_usd": _google_rate(prop.get("rate_per_night")) if usd else None,
            "total_rate_usd": _google_rate(prop.get("total_rate")) if usd else None,
            "rating": rating if type(rating) in (int, float) and 0 < rating <= 5 else None,
            "amenities": amenities, "summary": prop.get("description") or ", ".join(amenities[:5]),
        })
    hotels.sort(key=lambda h: h["price_per_night_usd"] is None)
    return hotels[:5]


def hotel_quotes(results, nights=None):
    if isinstance(results, str):
        try:
            results = json.loads(results)
        except ValueError:
            results = []
    if isinstance(results, dict):
        results = results.get("hotels")
    prices = {}
    totals = {}
    if isinstance(results, list):
        for i, hotel in enumerate(results, 1):
            value = nightly_usd(hotel.get("price_per_night_usd")) if isinstance(hotel, dict) else None
            if value and 0.005 <= value < 10**12:
                key = str(i)
                prices[key] = cents(Decimal(str(value)))
                if not nights or hotel.get("provider") != "Google Hotels":
                    continue
                try:
                    stay = date.fromisoformat(hotel["check_out"]) - date.fromisoformat(hotel["check_in"])
                except (ValueError, TypeError, KeyError):
                    continue
                total = nightly_usd(hotel.get("total_rate_usd"))
                if total and stay.days == nights:
                    # Google rounds each displayed USD amount to whole dollars.
                    quoted = cents(Decimal(str(total)))
                    if abs(quoted - prices[key] * nights) <= Decimal(nights + 1) / 2:
                        totals[key] = quoted
    return prices, totals


def hotel_prices(results):
    return hotel_quotes(results)[0]


def budget_rate(results, cheapest):
    prices = hotel_prices(results).values()
    if not prices:
        return 100.0, "No usable nightly prices were available. The budget assumes"
    if cheapest:
        return min(prices), "Lowest nightly rate found"
    return cents(sum(prices) / len(prices)), "Average nightly rate found"
