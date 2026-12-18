"""Coordinate all Groq HTTP attempts on one itinerary's async transport."""

import asyncio
import logging
import math
import re
from time import monotonic

import httpx

log = logging.getLogger(__name__)
DAY_TIMEOUT_SECONDS = 60
_UNITS = {"ms": .001, "s": 1, "m": 60, "h": 3600, "d": 86400}


def _seconds(value: str) -> float:
    """Groq sends decimal seconds or reset durations such as 1m2.5s."""
    if re.fullmatch(r"\d+(\.\d+)?", value):
        return float(value)
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|[smhd])", value)
    if "".join(n + unit for n, unit in parts) != value:
        return 0
    return sum(float(n) * _UNITS[unit] for n, unit in parts)


class GroqItineraryLimiter:
    def __init__(self):
        self._next = 0.0
        self._spacing = 0.0
        self._failures = 0
        self.exhausted = False

    def warning(self):
        minutes = max(1, math.ceil((self._next - monotonic()) / 60))
        return (f"Groq's quota paused itinerary generation. Try again in about "
                f"{minutes} minute{'s' if minutes != 1 else ''}.")

    async def before_request(self, request: httpx.Request):
        # Recheck after every sleep. A concurrent 429 may extend the deadline.
        # On this single event loop the check and reservation have no await.
        while (delay := self._next - monotonic()) > 0:
            if self.exhausted:
                raise RuntimeError("Groq quota unavailable for this itinerary")
            await asyncio.sleep(delay)
        self._next = monotonic() + self._spacing

    async def after_response(self, response: httpx.Response):
        headers = response.headers
        tokens = headers.get("x-ratelimit-remaining-tokens", "")
        requests = headers.get("x-ratelimit-remaining-requests", "")
        wait = 0.0
        if response.status_code == 429:
            self._failures = min(5, self._failures + 1)
            wait = (_seconds(headers.get("retry-after-ms", "")) / 1000
                    or _seconds(headers.get("retry-after", "")))
        elif response.is_success:
            self._failures = 0
        if not wait:
            for name, remaining in (("tokens", tokens), ("requests", requests)):
                if remaining == "0":
                    wait = max(wait, _seconds(headers.get("x-ratelimit-reset-" + name, "")) or 1)
        if response.status_code == 429 and not wait:
            wait = 2 ** self._failures
        if wait:
            self._next = max(self._next, monotonic() + wait)
            if wait >= DAY_TIMEOUT_SECONDS:
                self.exhausted = True
            # Stagger subsequent sends so workers don't all retry at once.
            self._spacing = 1.0
        if self.exhausted and response.is_error:
            # Stop the SDK's internal retries before control returns to our wrapper.
            response.headers["x-should-retry"] = "false"
        if wait or tokens or requests:
            log.info("[itinerary] groq tokens=%s requests=%s wait=%.2fs",
                     tokens if tokens.isdecimal() else "-",
                     requests if requests.isdecimal() else "-", max(0, self._next - monotonic()))
