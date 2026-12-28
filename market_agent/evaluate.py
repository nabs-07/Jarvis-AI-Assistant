import sys

import numpy as np
import pandas as pd

from market_agent import data, models


def walk_forward(series, h=5, origins=40, step=2, min_train=100):
    """Pretend it is an earlier day, forecast h days ahead, compare with what really happened,
    and repeat for many earlier days. Returns one row per model."""
    series = series.dropna()
    n = len(series)
    last = n - h
    points = [t for t in range(last - (origins - 1) * step, last + 1, step) if t >= min_train]
    rows = {name: {"abs": [], "pct": [], "hit": []} for name in models.MODELS}
    for t in points:
        train = series.iloc[:t]
        base = float(train.iloc[-1])
        actual = float(series.iloc[t + h - 1])
        for name, fn in models.MODELS.items():
            try:
                pred = float(fn(train, h)[-1])
            except Exception:
                continue
            rows[name]["abs"].append(abs(pred - actual))
            rows[name]["pct"].append(abs(pred - actual) / actual * 100)
            if pred != base and actual != base:
                rows[name]["hit"].append(np.sign(pred - base) == np.sign(actual - base))
    table = pd.DataFrame({
        name: {
            "MAE": np.mean(v["abs"]) if v["abs"] else np.nan,
            "MAPE %": np.mean(v["pct"]) if v["pct"] else np.nan,
            "direction right %": 100 * np.mean(v["hit"]) if v["hit"] else np.nan,
        }
        for name, v in rows.items()
    }).T
    table["skill vs naive"] = 1 - table["MAE"] / table.loc["naive", "MAE"]
    return table, len(points)


def report(label, series, horizons=(1, 5)):
    print(f"\n=== {label}: {len(series)} days of history, ending {series.index[-1].date()} ===")
    for h in horizons:
        table, n = walk_forward(series, h=h)
        print(f"\nForecasting {h} trading day(s) ahead, tested on {n} past start days:")
        print(table.round(3).to_string())
    print("\nskill vs naive: above 0 = better than 'tomorrow looks like today'; below 0 = worse.")
    print("This is a statistical experiment, not financial advice.")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "gold"
    if which == "gold":
        report("Gold (PKR per tola, 24K, international parity)", data.gold_pkr_per_tola())
    elif which == "brent":
        report("Brent crude (USD per barrel)", data.load_history(data.SYMBOLS["brent"]))
    else:
        report(which, data.load_history(which))