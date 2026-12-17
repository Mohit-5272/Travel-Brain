"""Resolve only user instructions into checkpointed trip pricing preferences."""
from datetime import date
import json
import os
import re

from src.utils.money import MONEY, read_money

_CLEAR = re.compile(r"\b(?:clear|remove|drop|no|forget)(?: my| the| trip| total)* budget\b", re.I)
_CATEGORY = re.compile(r"\b(hotels?|accommodation|lodging|flights?|airfare|tickets?)\b", re.I)
_PER_PERSON = re.compile(r"(?:per (?:person|travell?er)|each|/person|pp)\b", re.I)
_FX = re.compile(r"\b1\s*USD\s*=\s*(\d+(?:\.\d+)?)\s*(INR|JPY)\b", re.I)


def _apply(pricing, text, *, legacy=False):
    text = text.lower()
    if _CLEAR.search(text):
        pricing.pop("cap", None)
        pricing.pop("question", None)
    for match in MONEY.finditer(text):
        before = text[:match.start()]
        after = text[match.end():]
        prefix = re.split(r"[.;\n]|\band\b", before)[-1]
        explicit = re.search(r"\b(?:budget|cap|spend|limit)(?:\s+(?:of|is|was|to|under|at|for|around|about|up to))?\s*[:=]?\s*$", prefix)
        category = list(_CATEGORY.finditer(prefix))
        key = "cap"
        if category and not re.search(r"(?:trip|total|overall) budget|with (?:a )?budget", prefix):
            key = "flight_cap" if category[-1][1].startswith(("flight", "airfare", "ticket")) else "hotel_cap"
        if re.match(r"\s*(?:per|/|a)\s*night", after):
            key = "hotel_cap"
        if legacy and (not explicit or key != "cap"):
            continue
        if not explicit and not re.search(r"\b(?:under|below|up to|less than|within|maximum|max|for|with)\s*$", prefix):
            if key != "cap" or (before.strip() and not re.search(r"\b(?:plan|organize)\b.*\btrip\b", prefix)):
                continue
        if re.match(r"\s*(?:for )?(?:flights?|airfare|tickets?)\b", after):
            key = "flight_cap"
        elif re.match(r"\s*(?:for )?hotels?\b", after):
            key = "hotel_cap"
        try:
            money = read_money(match)
        except ValueError:
            pricing["question"] = "Please specify a valid budget and currency, such as USD, INR or JPY."
            continue
        per_person = _PER_PERSON.match(after.strip()) or re.search(r"per person budget", prefix)
        if per_person and re.search(r"\btotal\b", after):
            pricing["question"] = "Is the budget per traveler or for the whole party?"
            continue
        pricing[key] = {**money, "scope": "per_person" if per_person else "party"}
        pricing.pop("question", None)
    if re.search(r"\bbudget\s*(?:of |is |to )?(?:[a-z]{3}\s*|[^\w\s])?\d", text) and not MONEY.search(text):
        pricing["question"] = "Which currency is the trip budget in? Please include USD, INR or JPY."


def pricing_for_turn(state, reset=False):
    pricing = {} if reset else dict(state.get("pricing") or {})
    pricing.pop("selection_warning", None)
    if not reset and "pricing" not in state:
        for msg in state.get("messages", [])[:-1]:
            if getattr(msg, "type", "") == "human" and isinstance(msg.content, str):
                _apply(pricing, msg.content, legacy=True)
    text = state["user_query"]
    rates = dict(pricing.get("rates", {}))
    for match in _FX.finditer(text):
        rates[match[2].upper()] = {"per_usd": match[1], "date": date.today().isoformat(), "source": "user"}
    pricing["rates"] = rates
    _apply(pricing, _FX.sub("", text))
    if re.search(r"\bone[ -]way\b", text, re.I):
        pricing["coverage"] = "one_way"
    elif re.search(r"\b(round[ -]trip|return flight)\b", text, re.I):
        pricing["coverage"] = "return"
    cabin = re.search(r"\b(premium economy|economy|business|first) (?:class|flights?)\b", text, re.I)
    if cabin:
        pricing["cabin"] = cabin[1].lower()
    return pricing


def research_constraints(state):
    pricing = state.get("pricing", {})
    context = {key: pricing[key] for key in ("cap", "hotel_cap", "flight_cap", "cabin") if key in pricing}
    context.update(travelers=state.get("travelers") or 2, coverage=pricing.get("coverage", "return"))
    return json.dumps(context)


def exchange_rates(pricing):
    try:
        rates = json.loads(os.getenv("TRAVEL_FX_RATES", "{}"))
    except ValueError:
        rates = {}
    configured = {code: {**entry, "source": "configured"} for code, entry in rates.items()
                  if isinstance(entry, dict)} if isinstance(rates, dict) else {}
    return {**configured, **pricing.get("rates", {})}
