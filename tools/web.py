"""Web search, news, weather and reading web pages (no API keys needed)."""
import re
from html.parser import HTMLParser

import requests
from ddgs import DDGS

import config
from .registry import tool

HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) JarvisAssistant/1.0"}


@tool("web_search", "Search the web for current information. Returns titles, links and snippets.",
      {"query": {"type": "string"}}, ["query"])
def web_search(query):
    results = DDGS().text(query, max_results=6)
    return [{"title": r.get("title"), "url": r.get("href"), "snippet": r.get("body")} for r in results]


@tool("get_news", "Get the latest news headlines on a topic (or general news if no topic).",
      {"topic": {"type": "string"}})
def get_news(topic="top news today"):
    results = DDGS().news(topic or "top news today", max_results=8)
    return [{"title": r.get("title"), "source": r.get("source"), "date": r.get("date"),
             "url": r.get("url")} for r in results]


WEATHER_CODES = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog",
                 48: "fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
                 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow",
                 75: "heavy snow", 80: "rain showers", 81: "rain showers", 82: "violent showers",
                 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


def _geocode(place):
    """Find a place. 'Town, State, Country' is matched part by part, and a part only
    counts if the result's state or country agrees with the other parts."""
    parts = [p.strip() for p in place.split(",") if p.strip()]
    for q in [place] + (parts if len(parts) > 1 else []):
        results = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                               params={"name": q, "count": 10}, timeout=10).json().get("results") or []
        if q == place:
            if results:
                return results[0]
            continue
        others = {p.lower() for p in parts if p != q}
        for r in results:
            if {str(r.get("admin1", "")).lower(), str(r.get("country", "")).lower()} & others:
                return r
    return None


@tool("get_weather", "Get current weather and a 3-day forecast for a city.",
      {"city": {"type": "string", "description": "City name; leave empty for the user's home city"}})
def get_weather(city=""):
    city = city or config.HOME_CITY
    if not city:
        return "No city given and HOME_CITY is not set in .env. Ask the user which city."
    place = _geocode(city)
    if not place:
        return f"Couldn't find a place called {city}. Try a town or city name, e.g. 'Mangaluru'."
    w = requests.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        "forecast_days": 3,
    }).json()
    cur, daily = w["current"], w["daily"]
    return {
        "place": ", ".join(x for x in (place["name"], place.get("admin1"), place.get("country")) if x),
        "now": {"temp_c": cur["temperature_2m"], "feels_like_c": cur["apparent_temperature"],
                "humidity": cur["relative_humidity_2m"], "wind_kmh": cur["wind_speed_10m"],
                "conditions": WEATHER_CODES.get(cur["weather_code"], "unknown")},
        "forecast": [{"date": daily["time"][i], "min_c": daily["temperature_2m_min"][i],
                      "max_c": daily["temperature_2m_max"][i],
                      "rain_chance": daily["precipitation_probability_max"][i],
                      "conditions": WEATHER_CODES.get(daily["weather_code"][i], "unknown")}
                     for i in range(len(daily["time"]))],
    }


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "header", "footer", "nav"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())


def html_to_text(html):
    p = _TextExtractor()
    p.feed(html)
    return re.sub(r"\s+", " ", " ".join(p.parts))


@tool("read_webpage", "Fetch a web page and return its main text, to read an article or search result.",
      {"url": {"type": "string"}}, ["url"])
def read_webpage(url):
    r = requests.get(url, headers=HEADERS, timeout=15)
    r.raise_for_status()
    return html_to_text(r.text)[:6000]
