import asyncio
import logging
import re
import time
from functools import lru_cache

from langchain_groq import ChatGroq

from src.clients.gemini import GeminiItinerary
from src.clients.groq_limits import GroqItineraryLimiter
from src.config import settings
from src.config.session import MissingCredentialsError, resolve_groq_api_key
from src.config.settings import GROQ_MODEL, GROQ_ITINERARY_MODEL

log = logging.getLogger(__name__)


class RateLimitedChatGroq:
    """Wrapper around ChatGroq that automatically catches 429 rate limit errors

    and sleeps for the exact time requested by Groq's API before retrying.
    """

    def __init__(self, chat_groq: ChatGroq, limiter: GroqItineraryLimiter | None = None):
        self._chat_groq = chat_groq
        self.limiter = limiter

    @staticmethod
    def _delay(error, attempt):
        message = str(error)
        if not any(marker in message for marker in ("rate_limit_exceeded", "429", "Rate limit")):
            return None
        match = re.search(r"try again in (\d+(?:\.\d+)?)s", message)
        delay = float(match[1]) + 1.0 if match else attempt * 6.0
        log.warning("Groq rate limit reached. Waiting %.1fs before retrying (attempt %d/5)...",
                    delay, attempt)
        return delay

    def invoke(self, *args, **kwargs):
        for attempt in range(1, 6):
            try:
                return self._chat_groq.invoke(*args, **kwargs)
            except Exception as error:
                delay = self._delay(error, attempt)
                if delay is None:
                    raise
                time.sleep(delay)
        return self._chat_groq.invoke(*args, **kwargs)

    async def ainvoke(self, *args, **kwargs):
        for attempt in range(1, 6):
            try:
                return await self._chat_groq.ainvoke(*args, **kwargs)
            except Exception as error:
                if self.limiter and self.limiter.exhausted:
                    raise
                delay = self._delay(error, attempt)
                if delay is None:
                    raise
                await asyncio.sleep(delay)
        return await self._chat_groq.ainvoke(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._chat_groq, name)


@lru_cache(maxsize=8)
def _build_llm(model: str, api_key: str) -> RateLimitedChatGroq:
    raw_llm = ChatGroq(model=model, api_key=api_key, max_retries=3)
    return RateLimitedChatGroq(raw_llm)


@lru_cache(maxsize=8)
def _build_single_attempt(model: str, api_key: str) -> ChatGroq:
    # These agents have local fallbacks on timeout or 429.
    return ChatGroq(model=model, api_key=api_key, max_retries=0, timeout=10, temperature=0)


def get_llm(agent: str | None = None, *, http_async_client=None) -> RateLimitedChatGroq | ChatGroq | GeminiItinerary:
    """Keep the itinerary transport local to its event loop."""
    if agent == "itinerary" and settings.GEMINI_ITINERARY_API_KEY:
        return GeminiItinerary(http_async_client, settings.GEMINI_ITINERARY_MODEL,
                               settings.GEMINI_ITINERARY_API_KEY)
    key = resolve_groq_api_key(agent)
    if not key:
        raise MissingCredentialsError(["GROQ_API_KEY"])
    if agent in ("router", "visa", "summary"):
        return _build_single_attempt(GROQ_MODEL, key)
    if agent == "itinerary":
        limiter = None
        if http_async_client is not None:
            # Hook the shared transport so even retries inside the SDK are gated.
            limiter = GroqItineraryLimiter()
            http_async_client.event_hooks["request"].append(limiter.before_request)
            http_async_client.event_hooks["response"].append(limiter.after_response)
        return RateLimitedChatGroq(ChatGroq(
            model=GROQ_ITINERARY_MODEL, api_key=key, max_retries=3,
            # Leave time for SDK retries within the 60-second day attempt.
            http_async_client=http_async_client, timeout=15,
        ), limiter)
    return _build_llm(GROQ_MODEL, key)
