import logging
import re
import time
from functools import lru_cache

from langchain_groq import ChatGroq

from src.config.session import require, resolve_groq_api_key
from src.config.settings import GROQ_MODEL

log = logging.getLogger(__name__)


class RateLimitedChatGroq:
    """Wrapper around ChatGroq that automatically catches 429 rate limit errors

    and sleeps for the exact time requested by Groq's API before retrying.
    """

    def __init__(self, chat_groq: ChatGroq):
        self._chat_groq = chat_groq

    def invoke(self, *args, **kwargs):
        max_attempts = 5
        for attempt in range(max_attempts):
            try:
                return self._chat_groq.invoke(*args, **kwargs)
            except Exception as e:
                err_msg = str(e)
                if "rate_limit_exceeded" in err_msg or "429" in err_msg or "Rate limit" in err_msg:
                    match = re.search(r"try again in ([\d\.]+)s", err_msg)
                    wait_time = float(match.group(1)) + 1.0 if match else (attempt + 1) * 6.0
                    log.warning(
                        "Groq rate limit reached. Waiting %.1fs before retrying (attempt %d/%d)...",
                        wait_time,
                        attempt + 1,
                        max_attempts,
                    )
                    time.sleep(wait_time)
                else:
                    raise
        return self._chat_groq.invoke(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._chat_groq, name)


@lru_cache(maxsize=8)
def _build_llm(model: str, api_key: str) -> RateLimitedChatGroq:
    raw_llm = ChatGroq(model=model, api_key=api_key, max_retries=3)
    return RateLimitedChatGroq(raw_llm)


def get_llm() -> RateLimitedChatGroq:
    """
    The key comes from the current session if one supplied it, otherwise
    from the server's .env. One client is reused per distinct key.
    """

    require("GROQ_API_KEY")

    return _build_llm(GROQ_MODEL, resolve_groq_api_key())
