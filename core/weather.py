from datetime import datetime, timedelta

import requests

from core import config

_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_places = {}  # remembers cities we already looked up

CODES = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "heavy showers",
    85: "snow showers", 86: "snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}


def describe(code):
    return CODES.get(code, "unknown conditions")


def _n(x):
    """Round a number safely (the service sometimes sends nothing)."""
    return int(round(x)) if x is not None else 0


def _place(city):
    city = (city or "").strip() or config.HOME_CITY
    key = city.lower()
    if key in _places:
        return _places[key]
    r = requests.get(
        _GEO_URL,
        params={"name": city, "count": 1, "language": "en", "format": "json"},
        timeout=8,
    )
    r.raise_for_status()
    results = r.json().get("results") or []
    if not results:
        raise LookupError(f"I could not find a place called {city}.")
    p = results[0]
    place = {"name": p["name"], "lat": p["latitude"], "lon": p["longitude"]}
    _places[key] = place
    return place


def _forecast(place):
    r = requests.get(
        _FORECAST_URL,
        params={
            "latitude": place["lat"],
            "longitude": place["lon"],
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
            "hourly": "precipitation_probability",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max",
            "timezone": "auto",
            "forecast_days": 5,
        },
        timeout=8,
    )
    r.raise_for_status()
    return r.json()


def _rain_outlook(data):
    """Look at the next 24 hours and say when rain is likely."""
    now = datetime.fromisoformat(data["current"]["time"])
    times = data["hourly"]["time"]
    probs = data["hourly"]["precipitation_probability"]
    for t_str, p in zip(times, probs):
        t = datetime.fromisoformat(t_str)
        if now - timedelta(minutes=30) <= t <= now + timedelta(hours=24) and (p or 0) >= 50:
            when = t.strftime("%I %p").lstrip("0")
            day = "" if t.date() == now.date() else " tomorrow"
            return f"Rain is likely{day} around {when}, with about {p} percent chance."
    return "No significant rain is expected in the next 24 hours."


def _days(data, start, count):
    d = data["daily"]
    out = []
    for i in range(start, min(start + count, len(d["time"]))):
        day = datetime.strptime(d["time"][i], "%Y-%m-%d")
        out.append({
            "label": day.strftime("%a").upper(),
            "name": day.strftime("%A"),
            "desc": describe(d["weather_code"][i]),
            "hi": _n(d["temperature_2m_max"][i]),
            "lo": _n(d["temperature_2m_min"][i]),
            "rain": _n(d["precipitation_probability_max"][i]),
        })
    return out


def get_weather(city="", days_ahead=0):
    """Weather summary as plain text, for the AI to read out."""
    try:
        place = _place(city)
        data = _forecast(place)
    except LookupError as e:
        return str(e)
    except Exception:
        return "I could not reach the weather service. Please check the internet connection."

    try:
        days_ahead = max(0, min(4, int(days_ahead or 0)))
    except (TypeError, ValueError):
        days_ahead = 0

    name = place["name"]
    if days_ahead == 0:
        c = data["current"]
        today = _days(data, 0, 1)[0]
        text = (
            f"{name} right now: {_n(c['temperature_2m'])} degrees Celsius, {describe(c['weather_code'])}, "
            f"feels like {_n(c['apparent_temperature'])}, humidity {_n(c['relative_humidity_2m'])} percent, "
            f"wind {_n(c['wind_speed_10m'])} kilometres per hour. "
            f"Today: high {today['hi']}, low {today['lo']}, rain chance up to {today['rain']} percent. "
            f"{_rain_outlook(data)}"
        )
        uv = data["daily"]["uv_index_max"][0]
        if uv is not None and uv >= 8:
            text += f" The UV index is very high today, around {_n(uv)}."
        nxt = _days(data, 1, 2)
        if nxt:
            text += " Coming days: " + "; ".join(
                f"{x['name']} {x['desc']}, {x['hi']} over {x['lo']}" for x in nxt
            ) + "."
        return text + " Forecasts can change."

    day = _days(data, days_ahead, 1)
    if not day:
        return "The forecast does not reach that far."
    x = day[0]
    return (
        f"{name} on {x['name']}: {x['desc']}, high {x['hi']} degrees, low {x['lo']}, "
        f"rain chance up to {x['rain']} percent. Forecasts can change."
    )


def panel_data(city=""):
    """Structured data for the on-screen weather panel."""
    place = _place(city)
    data = _forecast(place)
    c = data["current"]
    today = _days(data, 0, 1)[0]
    return {
        "city": place["name"],
        "temp": _n(c["temperature_2m"]),
        "feels": _n(c["apparent_temperature"]),
        "humidity": _n(c["relative_humidity_2m"]),
        "wind": _n(c["wind_speed_10m"]),
        "desc": describe(c["weather_code"]),
        "hi": today["hi"],
        "lo": today["lo"],
        "rain_text": _rain_outlook(data),
        "days": _days(data, 1, 3),
    }


SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": (
                "Get the current weather and the forecast (up to 5 days) for a city. "
                "Leave city empty for the user's home city."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string"},
                    "days_ahead": {
                        "type": "integer",
                        "description": "0 = now and today, 1 = tomorrow, up to 4",
                    },
                },
                "required": [],
            },
        },
    }
]

FUNCS = {"get_weather": get_weather}


if __name__ == "__main__":
    print(get_weather(), "\n")
    print(get_weather("London", 1), "\n")
    print(panel_data())