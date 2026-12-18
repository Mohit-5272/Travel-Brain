"""Explicit monetary inputs. JSON state stores decimal strings, never exchange-rate guesses."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

CENT = Decimal("0.01")
NUMBER = r"(?:\d{1,2}(?:,\d{2})+,\d{3}|\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
CURRENCY = r"US\$|USD|\$|INR|₹|JPY|¥|dollars?|rupees?|yen"
MONEY = re.compile(rf"(?<![\d.,-])(?:(?P<prefix>{CURRENCY})\s*(?P<n>{NUMBER})|(?P<value>{NUMBER})\s*(?P<suffix>{CURRENCY}))(?!\w|[.,]\d)", re.I)


def cents(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def amount(value, currency):
    text = str(value).strip()
    if currency not in ("USD", "INR", "JPY") or not re.fullmatch(NUMBER, text):
        raise ValueError("Invalid amount")
    if currency != "INR" and "," in text and not re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d{1,2})?", text):
        raise ValueError("Invalid grouping")
    result = Decimal(text.replace(",", ""))
    if not 0 < result < 10**12:
        raise ValueError("Invalid price")
    return result


def read_money(match):
    unit = (match["prefix"] or match["suffix"]).upper()
    currency = {"₹": "INR", "RUPEES": "INR", "RUPEE": "INR", "YEN": "JPY", "¥": None,
                "DOLLARS": "USD", "DOLLAR": "USD", "$": "USD", "US$": "USD"}.get(unit, unit)
    return {"currency": currency, "amount": str(amount(match["n"] or match["value"], currency))}


def usd(value, currency, rates, today):
    """Rates are local units per USD. A missing or outdated rate blocks conversion."""
    if currency == "USD":
        return cents(value), None
    try:
        entry = rates[currency]
        rate = Decimal(str(entry["per_usd"]))
        age = (today - date.fromisoformat(entry["date"])).days
        if not (0 <= age <= 7 and rate.is_finite() and Decimal(".000001") <= rate <= 10**9):
            raise ValueError
        return cents(value / rate), {"currency": currency, "per_usd": str(rate),
                                     "date": entry["date"], "source": entry["source"]}
    except (InvalidOperation, TypeError, ValueError, KeyError):
        raise ValueError("A recent exchange rate is required") from None
