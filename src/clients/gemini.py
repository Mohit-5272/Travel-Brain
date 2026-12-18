"""Async Gemini client shared by the workers for one itinerary."""

import asyncio
import re

import httpx
from langchain_core.messages import AIMessage


class GeminiItinerary:
    def __init__(self, transport: httpx.AsyncClient, model: str, key: str):
        if not re.fullmatch(r"[\w.-]+", model):
            raise ValueError("Invalid Gemini itinerary model ID")
        self._url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        self._transport = transport
        self._key = key
        self._resume_at = 0.0

    @staticmethod
    def _retry_delay(response, fallback):
        # Google may send either Retry-After seconds or a protobuf RetryInfo duration.
        delay = response.headers.get("retry-after")
        if not delay:
            try:
                details = response.json()["error"]["details"]
                delay = next((d["retryDelay"] for d in details if "retryDelay" in d), None)
            except (ValueError, KeyError, TypeError):
                return fallback
        if delay and re.fullmatch(r"\d+(\.\d+)?s?", str(delay)):
            return max(1.0, float(str(delay).rstrip("s")))
        return fallback

    async def ainvoke(self, messages) -> AIMessage:
        system, request = messages
        payload = {
            "systemInstruction": {"parts": [{"text": system.content}]},
            "contents": [{"role": "user", "parts": [{"text": request.content}]}],
            "generationConfig": {"thinkingConfig": {"thinkingLevel": "LOW"}},
        }
        loop = asyncio.get_running_loop()
        for attempt in range(4):
            while self._resume_at > loop.time():
                await asyncio.sleep(self._resume_at - loop.time())
            try:
                response = await self._transport.post(
                    self._url, headers={"x-goog-api-key": self._key}, json=payload,
                    timeout=httpx.Timeout(45, connect=5),
                )
            except httpx.TransportError:
                if attempt == 3:
                    raise
                await asyncio.sleep(2 ** attempt)
                continue
            if response.status_code == 429:
                delay = self._retry_delay(response, 2 ** attempt)
                self._resume_at = max(self._resume_at, loop.time() + delay)
                if attempt < 3:
                    continue
            if response.status_code in (408, 500, 502, 503, 504) and attempt < 3:
                await asyncio.sleep(2 ** attempt)
                continue
            response.raise_for_status()
            candidates = response.json().get("candidates") or []
            if not candidates or candidates[0].get("finishReason") != "STOP":
                raise ValueError("Incomplete Gemini itinerary")
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            if not text:
                raise ValueError("Empty Gemini itinerary")
            return AIMessage(content=text)
