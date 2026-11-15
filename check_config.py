"""
Stdin/stdout bridge for credential validation.

Express.js spawns this to validate API keys before storing them in session.
No web server, no FastAPI.

Usage:
    echo '{"action":"check_groq","key":"gsk_..."}' | uv run python check_config.py
    echo '{"action":"check_db","url":"postgresql://..."}' | uv run python check_config.py
    echo '{"action":"status","groq_api_key":"...","database_url":"..."}' | uv run python check_config.py
"""

import json
import os
import sys
import traceback

from dotenv import load_dotenv

load_dotenv()

from src.config.session import Credentials, credential_status, use_credentials
from src.config.settings import normalize_database_url


GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"


def check_groq_api_key(api_key):
    """Validate a Groq API key by listing models."""
    import requests

    try:
        response = requests.get(
            GROQ_MODELS_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )
    except requests.RequestException as error:
        return False, f"Could not reach Groq: {error}"

    if response.status_code == 401:
        return False, "Groq rejected this key (401 Unauthorized)."

    if not response.ok:
        return False, f"Groq returned HTTP {response.status_code}."

    return True, "Key accepted by Groq."


def check_database_url(database_url):
    """Validate a PostgreSQL connection string."""
    import psycopg

    try:
        connection = psycopg.connect(
            normalize_database_url(database_url),
            connect_timeout=10,
        )
    except Exception as error:
        return False, f"Could not connect: {error}"

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception as error:
        return False, f"Connected, but the test query failed: {error}"
    finally:
        connection.close()

    return True, "Connected successfully."


def main():
    try:
        raw = sys.stdin.read()
        request = json.loads(raw)
        action = request.get("action", "")

        if action == "check_groq":
            ok, detail = check_groq_api_key(request["key"])
            json.dump({"ok": ok, "detail": detail}, sys.stdout)

        elif action == "check_db":
            ok, detail = check_database_url(request["url"])
            json.dump({"ok": ok, "detail": detail}, sys.stdout)

        elif action == "status":
            credentials = Credentials(
                groq_api_key=request.get("groq_api_key"),
                database_url=request.get("database_url"),
            )
            with use_credentials(credentials):
                status = credential_status()
            json.dump(status, sys.stdout, default=str)

        elif action == "cache_status":
            from src.clients import cache
            json.dump(cache.status(), sys.stdout, default=str)

        else:
            json.dump({"ok": False, "detail": f"Unknown action: {action}"}, sys.stdout)

    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        json.dump({"ok": False, "detail": str(e)}, sys.stdout, default=str)


if __name__ == "__main__":
    main()
