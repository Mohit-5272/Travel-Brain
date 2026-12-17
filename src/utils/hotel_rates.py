"""Normalize nightly USD amounts from hotel search and older checkpoints."""
import json
import math
import re
from decimal import Decimal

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


def hotel_prices(results):
    if isinstance(results, str):
        try:
            results = json.loads(results)
        except ValueError:
            results = []
    if isinstance(results, dict):
        results = results.get("hotels")
    prices = {}
    if isinstance(results, list):
        for i, hotel in enumerate(results, 1):
            value = nightly_usd(hotel.get("price_per_night_usd")) if isinstance(hotel, dict) else None
            if value and 0.005 <= value < 10**12:
                prices[str(i)] = cents(Decimal(str(value)))
    return prices


def budget_rate(results, cheapest):
    prices = hotel_prices(results).values()
    if not prices:
        return 100.0, "No usable nightly prices were available. The budget assumes"
    if cheapest:
        return min(prices), "Lowest nightly rate found"
    return cents(sum(prices) / len(prices)), "Average nightly rate found"
