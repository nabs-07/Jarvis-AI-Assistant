import numpy as np
import pandas as pd


# ---------------- the models: each takes a price Series and a horizon (days) ----------------
def naive(series, h):
    """Tomorrow looks like today. Hard to beat, so everything else is judged against it."""
    return np.repeat(float(series.iloc[-1]), h)


def drift(series, h, window=30):
    """Continue the average daily change of the last `window` days."""
    tail = series.tail(window)
    slope = (float(tail.iloc[-1]) - float(tail.iloc[0])) / max(len(tail) - 1, 1)
    return float(series.iloc[-1]) + slope * np.arange(1, h + 1)


def moving_average(series, h, window=10):
    return np.repeat(float(series.tail(window).mean()), h)


def holt(series, h):
    """Exponential smoothing with a damped trend."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    fit = ExponentialSmoothing(series.values, trend="add", damped_trend=True,
                               initialization_method="estimated").fit()
    return np.asarray(fit.forecast(h), dtype=float)


def arima(series, h, order=(1, 1, 1)):
    from statsmodels.tsa.arima.model import ARIMA
    fit = ARIMA(series.values, order=order).fit()
    return np.asarray(fit.forecast(h), dtype=float)


def ridge(series, h, lags=10):
    """Regression on the last 10 daily returns (a small, regularised machine-learning model)."""
    from sklearn.linear_model import Ridge
    r = np.log(series).diff().dropna().values
    if len(r) < lags + 30:
        return naive(series, h)
    X = np.array([r[i - lags:i] for i in range(lags, len(r))])
    y = r[lags:]
    model = Ridge(alpha=1.0).fit(X, y)
    hist, price, out = list(r[-lags:]), float(series.iloc[-1]), []
    for _ in range(h):
        step = float(model.predict(np.array(hist[-lags:]).reshape(1, -1))[0])
        price *= float(np.exp(step))
        out.append(price)
        hist.append(step)
    return np.array(out)


MODELS = {
    "naive": naive,
    "drift": drift,
    "moving_average": moving_average,
    "holt": holt,
    "arima": arima,
    "ridge": ridge,
}


# ---------------- forecast with an uncertainty band ----------------
def _daily_sigma(series, window=60):
    d = series.diff().dropna()
    return float(d.tail(window).std()) if len(d) > 5 else 0.0


def forecast(series, h=5, model="arima", lookback=250, quantiles=(0.10, 0.90)):
    """Forecast the next h trading days. The range (about 80%) comes from how much the price
    really moved over k days during the last year, so it is based on history, not on a formula."""
    series = series.dropna()
    note = ""
    try:
        mean = np.asarray(MODELS[model](series, h), dtype=float)
    except Exception as e:
        mean = naive(series, h)
        note = f"{model} failed ({str(e)[:60]}), so the naive forecast was used"
    lows, highs = [], []
    for k in range(1, h + 1):
        changes = series.diff(k).dropna().tail(lookback)
        if len(changes) >= 20:
            lo, hi = float(np.quantile(changes, quantiles[0])), float(np.quantile(changes, quantiles[1]))
        else:
            sig = _daily_sigma(series) * np.sqrt(k)
            lo, hi = -1.28 * sig, 1.28 * sig
        lows.append(mean[k - 1] + lo)
        highs.append(mean[k - 1] + hi)
    dates = pd.bdate_range(series.index[-1] + pd.Timedelta(days=1), periods=h)
    return {
        "model": model, "dates": [d.date() for d in dates],
        "mean": mean, "low": np.array(lows), "high": np.array(highs),
        "last": float(series.iloc[-1]), "last_date": series.index[-1].date(), "note": note,
    }