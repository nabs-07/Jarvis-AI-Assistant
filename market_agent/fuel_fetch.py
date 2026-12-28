import csv
import html as htmlmod
import os
import re
import sys
from datetime import date

import requests

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(_ROOT, "data", "fuel_prices.csv")
DEFAULT_URL = "https://propakistani.pk/2026/12/24/petrol-price-increased-3rd-day-in-a-row/"

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], 1)}
_ROW = re.compile(
    r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")\b[^\d\n]*?(\d{3}(?:\.\d+)?)[^\d\n]*?(\d{3}(?:\.\d+)?)",
    re.I)


def fetch_text(url):
    r = requests.get(url, timeout=25, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"})
    r.raise_for_status()
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", r.text)
    h = re.sub(r"(?i)</tr\s*>", "\n", h)
    h = re.sub(r"(?i)</t[dh]\s*>", " | ", h)
    h = re.sub(r"(?s)<[^>]+>", " ", h)
    return htmlmod.unescape(h)


def parse(text, ref_year, ref_month):
    """Find table rows like '04 November | Wednesday | Rs. 362.00 | Rs. 387.81'."""
    i = text.lower().find("daily revisions")
    if i >= 0:
        text = text[i:]
    j = text.find("Stay Connected")
    if j > 0:
        text = text[:j]
    rows = {}
    for m in _ROW.finditer(text):
        day, month = int(m.group(1)), MONTHS[m.group(2).lower()]
        petrol, diesel = float(m.group(3)), float(m.group(4))
        if not (150 <= petrol <= 700 and 150 <= diesel <= 700):
            continue
        year = ref_year if month <= ref_month else ref_year - 1
        try:
            rows[date(year, month, day)] = (petrol, diesel)
        except ValueError:
            continue
    return dict(sorted(rows.items()))


def main():
    args = sys.argv[1:]
    today = date.today()
    if args[:1] == ["--paste"] and len(args) == 2:
        with open(args[1], encoding="utf-8", errors="ignore") as f:
            text = f.read()
        ref_year, ref_month = today.year, today.month
        source = args[1]
    else:
        url = args[0] if args else DEFAULT_URL
        m = re.search(r"/(\d{4})/(\d{2})/", url)
        ref_year, ref_month = (int(m.group(1)), int(m.group(2))) if m else (today.year, today.month)
        print("Downloading", url)
        text = fetch_text(url)
        source = url

    rows = parse(text, ref_year, ref_month)
    if len(rows) < 30:
        print(f"Only {len(rows)} price rows found, which is too few. Nothing was written.")
        print("Try another ProPakistani fuel-price article link, or save the table text and run:")
        print("  python -m market_agent.fuel_fetch --paste data\\fuel_paste.txt")
        return
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "petrol", "diesel"])
        for d, (p, dsl) in rows.items():
            w.writerow([d.isoformat(), p, dsl])
    first, last = list(rows)[0], list(rows)[-1]
    print(f"Saved {len(rows)} days ({first} to {last}) to {OUT}")
    print(f"Latest: petrol {rows[last][0]}, diesel {rows[last][1]}  (source: {source})")
    if (today - last).days > 3:
        print(f"Warning: the newest row is {(today - last).days} days old. Pass a newer article link to update it.")


if __name__ == "__main__":
    main()