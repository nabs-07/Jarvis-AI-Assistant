import time

import requests


def try_url(name, url):
    t0 = time.time()
    try:
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        print(f"{name:26} HTTP {r.status_code}  {len(r.content):7} bytes  {time.time() - t0:.1f}s  {r.text[:50]!r}")
    except Exception as e:
        print(f"{name:26} FAILED  {str(e)[:80]}")


try_url("Yahoo chart (gold)", "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=5d&interval=1d")
try_url("Yahoo cookie host", "https://fc.yahoo.com")
try_url("Stooq gold XAUUSD", "https://stooq.com/q/d/l/?s=xauusd&i=d")
try_url("Stooq USD/PKR", "https://stooq.com/q/d/l/?s=usdpkr&i=d")
try_url("Stooq Brent futures", "https://stooq.com/q/d/l/?s=cb.f&i=d")
try_url("Stooq KSE-100", "https://stooq.com/q/d/l/?s=%5Ekse&i=d")
try_url("Gold price API", "https://api.gold-api.com/price/XAU")