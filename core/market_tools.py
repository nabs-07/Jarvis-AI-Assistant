import numpy as np
import requests

ALIASES = {
    "gold": "gold", "xau": "gold",
    "brent": "brent", "oil": "brent", "crude": "brent",
    "dollar": "usdpkr", "usd": "usdpkr", "usdpkr": "usdpkr", "rupee": "usdpkr", "pkr": "usdpkr",
    "petrol": "petrol", "diesel": "diesel", "fuel": "petrol",
}


def _fmt(x, decimals):
    return f"{x:,.{decimals}f}"


def _series_for(asset):
    """Return (series, label, unit, decimals) for a name like 'gold', 'oil' or a ticker like 'OGDC.KA'."""
    from market_agent import data

    key = str(asset or "").strip().lower()
    kind = ALIASES.get(key)
    if kind == "gold":
        return data.gold_pkr_per_tola(), "Gold (international parity estimate)", "rupees per tola", 0
    if kind == "brent":
        return data.load_history(data.SYMBOLS["brent"]), "Brent crude oil", "dollars per barrel", 2
    if kind == "usdpkr":
        return data.load_history(data.SYMBOLS["usdpkr"]), "The US dollar", "rupees per dollar", 2
    if kind in ("petrol", "diesel"):
        return data.fuel_history(kind), f"Pakistan {kind} price", "rupees per litre", 2
    symbol = str(asset or "").strip().upper()
    if not symbol:
        raise ValueError("No asset was named.")
    return data.load_history(symbol), symbol, "in its trading currency", 2


def get_gold_rate():
    """Current gold price in rupees per tola (24K), converted from the international price."""
    from market_agent import data

    try:
        fx = data.load_history(data.SYMBOLS["usdpkr"])
        usd_per_oz, source = None, "the latest daily close"
        try:
            usd_per_oz = float(requests.get("https://api.gold-api.com/price/XAU", timeout=6).json()["price"])
            source = "a live spot price"
        except Exception:
            pass
        if usd_per_oz is None:
            gold = data.load_history(data.SYMBOLS["gold"])
            usd_per_oz = float(gold.iloc[-1])
        per_tola = usd_per_oz * (data.TOLA_G / data.OZ_G) * float(fx.iloc[-1])
    except Exception as e:
        return f"I could not get the gold price: {str(e)[:120]}"
    return (
        f"Gold is about {_fmt(per_tola, 0)} rupees per tola (24 karat), converted from "
        f"{_fmt(usd_per_oz, 2)} dollars per ounce ({source}) at {_fmt(float(fx.iloc[-1]), 2)} rupees per dollar. "
        "This is an international-price estimate; local market rates usually differ a little."
    )


def get_market_quote(asset="gold"):
    """Latest price and recent change for gold, oil, the dollar, fuel or a stock ticker."""
    try:
        s, label, unit, dec = _series_for(asset)
    except Exception as e:
        return f"I could not get data for {asset}: {str(e)[:120]}"
    last = float(s.iloc[-1])
    prev = float(s.iloc[-2]) if len(s) > 1 else last
    week = float(s.iloc[-6]) if len(s) > 5 else prev
    return (
        f"{label}: {_fmt(last, dec)} {unit} on {s.index[-1].date()}. "
        f"That is {100 * (last / prev - 1):+.1f} percent on the previous close and "
        f"{100 * (last / week - 1):+.1f} percent over about five trading days."
    )


def _backtest_skill(series, h, model, origins=12, step=3):
    """Quick check: did this model beat 'no change' on recent history? 1 - error ratio, or None."""
    from market_agent import models

    errs_m, errs_n = [], []
    last = len(series) - h
    for t in range(last - (origins - 1) * step, last + 1, step):
        if t < 100:
            continue
        train = series.iloc[:t]
        actual = float(series.iloc[t + h - 1])
        try:
            pred = float(models.MODELS[model](train, h)[-1])
        except Exception:
            continue
        errs_m.append(abs(pred - actual))
        errs_n.append(abs(float(train.iloc[-1]) - actual))
    if len(errs_m) < 6 or not np.mean(errs_n):
        return None
    return 1 - float(np.mean(errs_m)) / float(np.mean(errs_n))


def forecast_market(asset="gold", days=5, model="arima"):
    """Forecast the next few trading days with an uncertainty range and an honest caveat."""
    try:
        days = max(1, min(10, int(days or 5)))
    except (TypeError, ValueError):
        days = 5

    # petrol and diesel use their own model (it needs the fuel price table)
    key = str(asset or "").strip().lower()
    if ALIASES.get(key) in ("petrol", "diesel"):
        try:
            from market_agent import fuel
            return fuel.forecast_text(ALIASES[key], days)
        except Exception as e:
            return f"I cannot forecast {asset} yet: {str(e)[:100]}"

    from market_agent import models

    model = model if model in models.MODELS else "arima"
    try:
        s, label, unit, dec = _series_for(asset)
        f = models.forecast(s, h=days, model=model)
        skill = _backtest_skill(s, days, model)
    except Exception as e:
        return f"I could not forecast {asset}: {str(e)[:120]}"

    text = (
        f"{label}: last {_fmt(f['last'], dec)} {unit} on {f['last_date']}. In {days} trading days the "
        f"{model} model puts it near {_fmt(f['mean'][-1], dec)}, with an 80 percent range of about "
        f"{_fmt(f['low'][-1], dec)} to {_fmt(f['high'][-1], dec)}."
    )
    if skill is None:
        text += " I could not back-test this model on this data."
    elif skill > 0.03:
        text += f" In a quick back-test it beat assuming no change by about {skill * 100:.0f} percent."
    elif skill < -0.03:
        text += " In a quick back-test it did worse than assuming no change, so trust the range more than the single number."
    else:
        text += " In a quick back-test it was no better than simply assuming no change."
    if f["note"]:
        text += f" Note: {f['note']}."
    return text + " Forecasts can be wrong, and this is not financial advice."


SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_gold_rate",
            "description": "Current gold price in Pakistani rupees per tola (24 karat), converted from the international price.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_market_quote",
            "description": (
                "Latest price and recent change for 'gold', 'oil' (Brent), 'dollar' (USD to PKR), "
                "'petrol', 'diesel', or a stock ticker such as OGDC.KA or AAPL."
            ),
            "parameters": {
                "type": "object",
                "properties": {"asset": {"type": "string"}},
                "required": ["asset"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forecast_market",
            "description": (
                "Forecast the next few trading days (1 to 10) for gold, oil, the dollar, petrol, "
                "diesel or a stock ticker, with an uncertainty range."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "asset": {"type": "string"},
                    "days": {"type": "integer", "description": "Trading days ahead, 1 to 10, default 5"},
                },
                "required": ["asset"],
            },
        },
    },
]

FUNCS = {
    "get_gold_rate": get_gold_rate,
    "get_market_quote": get_market_quote,
    "forecast_market": forecast_market,
}


if __name__ == "__main__":
    print(get_gold_rate(), "\n")
    print(get_market_quote("oil"), "\n")
    print(forecast_market("gold", 5))