"""Decode the shared SerpApi MCP envelope before provider-specific validation."""

import json


def decode_payload(result, *, plain_text_error=False):
    payload = result.structuredContent or {}
    payload = payload.get("result", payload) or (result.content[0].text if result.content else "")
    if not isinstance(payload, str):
        return payload
    try:
        return json.loads(payload)
    except ValueError:
        if plain_text_error:
            return {"error": payload}
        raise
