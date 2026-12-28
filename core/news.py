import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import requests

_BASE = "https://news.google.com/rss"
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

on_news = None  # optional hook: called with (topic, items) so the screen can show them


def _age(pub_date):
    try:
        mins = int((datetime.now(timezone.utc) - parsedate_to_datetime(pub_date)).total_seconds() // 60)
    except Exception:
        return ""
    if mins < 60:
        return f"{max(mins, 1)} minutes ago"
    if mins < 24 * 60:
        return f"{mins // 60} hours ago"
    return f"{mins // (24 * 60)} days ago"


def fetch(topic="", count=5):
    """Return a list of {title, source, link, age} for a topic (or top stories)."""
    topic = str(topic or "").strip()
    if topic:
        url = f"{_BASE}/search?q={quote_plus(topic)}+when:2d&hl=en-PK&gl=PK&ceid=PK:en"
    else:
        url = f"{_BASE}?hl=en-PK&gl=PK&ceid=PK:en"
    r = requests.get(url, headers={"User-Agent": _UA}, timeout=8)
    r.raise_for_status()
    root = ET.fromstring(r.content)

    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -(len(source) + 3)].strip()
        items.append({
            "title": title,
            "source": source or "an unnamed source",
            "link": (it.findtext("link") or "").strip(),
            "age": _age(it.findtext("pubDate") or ""),
        })
        if len(items) >= count:
            break
    return items


def get_news(topic="", count=5):
    """Headlines as plain text for the AI to summarize."""
    try:
        count = max(1, min(6, int(count or 5)))
    except (TypeError, ValueError):
        count = 5
    try:
        items = fetch(topic, count)
    except Exception:
        return "I could not reach the news service. Please check the internet connection."
    if not items:
        return f"I found no recent headlines about '{topic}'."
    if on_news:
        on_news(str(topic).strip() or "TOP STORIES", items)
    lines = [f"{i}. {x['title']} ({x['source']}, {x['age']})" for i, x in enumerate(items, 1)]
    label = f"about {topic}" if str(topic).strip() else "top stories"
    return (
        f"Headlines {label}, from Google News: " + " ".join(lines)
        + " I only have the headlines, not the full articles."
    )


SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_news",
            "description": (
                "Get recent news headlines with their sources. Leave topic empty for top stories, "
                "or give a topic such as 'AI' or 'cricket'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                    "count": {"type": "integer", "description": "How many headlines, 1 to 6"},
                },
                "required": [],
            },
        },
    }
]

FUNCS = {"get_news": get_news}


if __name__ == "__main__":
    print(get_news())
    print()
    print(get_news("artificial intelligence", 3))