import os
import time

import pandas as pd

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CACHE = os.path.join(_ROOT, "data", "market_cache")
_FUEL_CSV = os.path.join(_ROOT, "data", "fuel_prices.csv")

OZ_G, TOLA_G = 31.1034768, 11.6638038     # grams in a troy ounce, and in a tola
SYMBOLS = {"gold": "GC=F", "usdpkr": "PKR=X", "brent": "BZ=F"}


def _cache_path(symbol):
    safe = symbol.replace("^", "IDX_").replace("=", "_").replace(".", "_")
    return os.path.join(_CACHE, safe + ".csv")


def load_history(symbol, period="2y", max_age_hours=6):
    """Daily closing prices as a pandas Series (dates as the index).

    A local copy is reused while it is fresh, and also when the internet or Yahoo fails,
    so the agent keeps working (with slightly older data) instead of crashing."""
    path = _cache_path(symbol)
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_hours * 3600
    if not fresh:
        try:
            import yfinance as yf
        except ImportError:
            yf = None
            print("[market] the yfinance library is not installed", flush=True)
        if yf is not None:
            for p in dict.fromkeys([period, "1y", "6mo", "3mo"]):   # long range first, then shorter ones
                try:
                    df = yf.Ticker(symbol).history(period=p)
                except Exception as e:
                    print(f"[market] {symbol} ({p}): {str(e)[:80]}", flush=True)
                    df = None
                if df is not None and not df.empty:
                    s = df["Close"].copy()
                    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
                    os.makedirs(_CACHE, exist_ok=True)
                    s.to_csv(path, header=["close"])
                    print(f"[market] downloaded {symbol}: {len(s)} days (range {p})", flush=True)
                    break
                time.sleep(0.7)                                       # be gentle with Yahoo
    if os.path.exists(path):
        return pd.read_csv(path, index_col=0, parse_dates=True)["close"].dropna()
    raise RuntimeError(f"No data is available for {symbol}.")
GOLD_CANDIDATES = ["GC=F", "XAUUSD=X"]    # futures first, then the spot price


def load_best(candidates, period="2y", min_days=300):
    """Try several symbols for the same thing and keep the one with the longest history."""
    best, best_len = None, 0
    for sym in candidates:
        try:
            s = load_history(sym, period)
        except Exception:
            continue
        if len(s) > best_len:
            best, best_len = s, len(s)
        if best_len >= min_days:
            break
    if best is None:
        raise RuntimeError(f"No data is available for any of: {', '.join(candidates)}.")
    return best

def data_age_hours(symbol):
    path = _cache_path(symbol)
    return (time.time() - os.path.getmtime(path)) / 3600 if os.path.exists(path) else None


def gold_pkr_per_tola():
    """International gold price converted to PKR per tola (24K), as a daily series.
    This is an estimate: local market rates add a premium or discount."""
    gold = load_best(GOLD_CANDIDATES).rename("gold")
    fx = load_history(SYMBOLS["usdpkr"]).rename("fx")
    df = pd.concat([gold, fx], axis=1, sort=True).ffill().dropna()
    return (df["gold"] * (TOLA_G / OZ_G) * df["fx"]).rename("pkr_per_tola_24k")


def fuel_history(product="petrol"):
    """Past Pakistani pump prices from data/fuel_prices.csv (columns: date,petrol,diesel)."""
    if not os.path.exists(_FUEL_CSV):
        raise RuntimeError(f"Fuel history is missing. Create {_FUEL_CSV} with columns date,petrol,diesel.")
    df = pd.read_csv(_FUEL_CSV, parse_dates=["date"]).set_index("date").sort_index()
    return df[product].dropna()


if __name__ == "__main__":
    gold = gold_pkr_per_tola()
    print(f"Gold, international parity: Rs {gold.iloc[-1]:,.0f} per tola (24K) on {gold.index[-1].date()}")
    for name in ("brent", "usdpkr"):
        s = load_history(SYMBOLS[name])
        print(f"{name:8}: {s.iloc[-1]:,.2f} on {s.index[-1].date()}  ({len(s)} days of history)")
    s = load_history("OGDC.KA")
    print(f"OGDC.KA : {s.iloc[-1]:,.2f} on {s.index[-1].date()}")
    print("\nA second run uses the local copy, so it is instant and works offline.")