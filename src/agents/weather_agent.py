"""Fetches current weather and forecast for the extracted destination.

Optimization: current weather and forecast are fetched concurrently with
asyncio.gather() instead of two sequential asyncio.run() calls.
"""

import asyncio
import json
from datetime import datetime
from langchain_core.messages import AIMessage

from src.graph.state import TravelState
from src.agents.destination import extract_destination
from src.mcp_servers.local import forecast_mcp_search, weather_mcp_search
from src.utils.async_utils import unwrap


async def _fetch_weather_data(city: str):
    """Fetch current weather and forecast concurrently — saves ~5-8s vs sequential."""
    weather_raw, forecast_raw = await asyncio.gather(
        weather_mcp_search(city),
        forecast_mcp_search(city),
    )
    return weather_raw, forecast_raw


def aggregate_forecast_by_day(forecast_data: dict) -> list[dict]:
    """
    Aggregate 3-hourly forecast data into daily summaries.
    Returns: [{"date": "Mon Oct 15", "high_c": 28, "low_c": 22, "note": "Mostly sunny"}]
    """
    if not isinstance(forecast_data, dict) or 'forecast' not in forecast_data:
        return []

    daily_data = {}

    for item in forecast_data.get('forecast', []):
        dt_str = item.get('datetime', '')
        if not dt_str:
            continue

        try:
            dt = datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
            date_key = dt.strftime('%Y-%m-%d')
            day_label = dt.strftime('%a %b %d')

            if date_key not in daily_data:
                daily_data[date_key] = {'date': day_label, 'temps': [], 'conditions': []}

            temp = item.get('temperature')
            if temp is not None:
                daily_data[date_key]['temps'].append(float(temp))

            condition = item.get('weather', '')
            if condition:
                daily_data[date_key]['conditions'].append(condition)
        except (ValueError, AttributeError):
            continue

    result = []
    for date_key in sorted(daily_data.keys()):
        day = daily_data[date_key]
        temps = day['temps']
        if temps:
            conditions = day['conditions']
            result.append({
                'date':   day['date'],
                'high_c': round(max(temps), 1),
                'low_c':  round(min(temps), 1),
                'note':   max(set(conditions), key=conditions.count) if conditions else 'Variable',
            })

    return result[:5]


def weather_agent(state: TravelState):
    # Problem 3 fix: use persistent state["destination"] before falling back to
    # extracting destination from the (possibly vague) user_query.
    city = state.get("destination", "") or extract_destination(state["user_query"])

    # Concurrent fetch — saves ~5-8s over two sequential asyncio.run() calls
    try:
        weather_raw, forecast_raw = asyncio.run(_fetch_weather_data(city))
    except Exception:
        return {"weather_results": "Weather information unavailable."}

    weather_data  = unwrap(weather_raw)
    forecast_data = unwrap(forecast_raw)

    result = {}

    if isinstance(weather_data, dict) and 'city' in weather_data:
        result['current'] = {
            'city':          weather_data.get('city'),
            'temperature_c': weather_data.get('temperature_c'),
            'feels_like_c':  weather_data.get('feels_like_c'),
            'humidity':      weather_data.get('humidity'),
            'condition':     weather_data.get('condition'),
            'wind_speed':    weather_data.get('wind_speed'),
        }

    result['daily'] = aggregate_forecast_by_day(forecast_data)

    return {
        "weather_results": json.dumps(result),
        "messages": [AIMessage(content="Weather information fetched")],
    }
