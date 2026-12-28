import numpy as np
import pandas as pd

from market_agent import data

WINDOW = 7    # OGRA prices follow a seven-day average of international prices


def _rupee_oil():
    """Brent crude in rupees (Brent x USD/PKR), one value for every calendar day."""
    brent = data.load_history(data.SYMBOLS["brent"]).rename("brent")
    fx = data.load_history(data.SYMBOLS["usdpkr"]).rename("fx")
    both = pd.concat([brent, fx], axis=1, sort=True).ffill().dropna()
    rupees = both["brent"] * both["fx"]
    return rupees.reindex(pd.date_range(rupees.index.min(), rupees.index.max(), freq="D")).ffill()


def _pairs(product):
    price = data.fuel_history(product)
    driver = _rupee_oil().rolling(WINDOW).mean().rename("driver")
    df = pd.DataFrame({"price": price.reindex(driver.index), "driver": driver})
    df["next_price"] = df["price"].shift(-1)
    df["d_driver"] = df["driver"].diff()
    pairs = df.dropna(subset=["price", "next_price", "d_driver"]).copy()
    pairs["target"] = pairs["next_price"] - pairs["price"]
    return df, pairs


def _fit(pairs):
    if len(pairs) < 30:
        raise RuntimeError(f"Only {len(pairs)} consecutive daily price pairs; I need at least 30.")
    b, a = np.polyfit(pairs["d_driver"].values, pairs["target"].values, 1)
    resid = pairs["target"].values - (a + b * pairs["d_driver"].values)
    return float(a), float(b), float(np.std(resid))


def evaluate(product="petrol", test=40):
    """Walk-forward test: predict each next day's price and compare with 'no change'."""
    _, pairs = _pairs(product)
    _fit(pairs)
    test = max(10, min(test, len(pairs) // 3))
    err_model, err_naive = [], []
    for i in range(len(pairs) - test, len(pairs)):
        a, b, _ = _fit(pairs.iloc[:i])
        row = pairs.iloc[i]
        err_model.append(abs(row["price"] + a + b * row["d_driver"] - row["next_price"]))
        err_naive.append(abs(row["price"] - row["next_price"]))
    mae_m, mae_n = float(np.mean(err_model)), float(np.mean(err_naive))
    return {"mae_model": mae_m, "mae_naive": mae_n, "skill": 1 - mae_m / mae_n, "tests": test}


def forecast(product="petrol", days=5):
    df, pairs = _pairs(product)
    a, b, sd = _fit(pairs)
    last_date = df["price"].last_valid_index()
    price = float(df.loc[last_date, "price"])
    rupees = _rupee_oil()
    end = last_date + pd.Timedelta(days=days + 1)
    ext = rupees.reindex(pd.date_range(rupees.index.min(), max(end, rupees.index.max()), freq="D")).ffill()
    driver = ext.rolling(WINDOW).mean()          # future days hold the latest oil price flat
    means, lows, highs = [], [], []
    for j in range(1, days + 1):
        t = last_date + pd.Timedelta(days=j - 1)
        price += a + b * float(driver.loc[t] - driver.loc[t - pd.Timedelta(days=1)])
        band = 1.28 * sd * np.sqrt(j)
        means.append(price)
        lows.append(price - band)
        highs.append(price + band)
    return {"last": float(df.loc[last_date, "price"]), "last_date": last_date.date(),
            "mean": means, "low": lows, "high": highs}


def forecast_text(product="petrol", days=5):
    f = forecast(product, days)
    ev = evaluate(product)
    verdict = (f"In a back-test its one-day error was about {ev['mae_model']:.2f} rupees against "
               f"{ev['mae_naive']:.2f} for assuming no change")
    verdict += (f", so it was about {ev['skill'] * 100:.0f} percent better." if ev["skill"] > 0.03
                else ", so it was not clearly better." if ev["skill"] > -0.03
                else ", so it was worse.")
    return (
        f"Pakistan {product}: last published Rs {f['last']:,.2f} per litre on {f['last_date']}. "
        f"If Brent and the dollar stay where they are, the model puts it near Rs {f['mean'][-1]:,.2f} in "
        f"{days} days, with a range of about Rs {f['low'][-1]:,.2f} to Rs {f['high'][-1]:,.2f}. {verdict} "
        "OGRA follows a seven-day average of international prices, and the model uses Brent as a stand-in "
        "for them, so a sudden oil jump is not yet included. Forecasts can be wrong, and this is not financial advice."
    )


if __name__ == "__main__":
    for product in ("petrol", "diesel"):
        ev = evaluate(product)
        print(f"{product}: model error {ev['mae_model']:.2f} vs no-change {ev['mae_naive']:.2f} "
              f"(skill {ev['skill']:+.2f}, {ev['tests']} tests)")
        print(forecast_text(product, 5), "\n")