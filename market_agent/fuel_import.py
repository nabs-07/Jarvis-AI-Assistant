import os
import re

import pandas as pd

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTE = os.path.join(_ROOT, "data", "fuel_paste.txt")
CSV = os.path.join(_ROOT, "data", "fuel_prices.csv")
YEAR = 2026    # the daily-price table starts in July 2026

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
LINE = re.compile(
    r"(\d{1,2})\s+([A-Za-z]{3,9})\W+(?:[A-Za-z]+\W+)?(?:Rs\.?\s*)?([\d,]+\.\d+)\W+(?:Rs\.?\s*)?([\d,]+\.\d+)"
)


def main():
    if not os.path.exists(PASTE):
        raise SystemExit(f"Create {PASTE} and paste the price table into it first.")
    rows = []
    with open(PASTE, encoding="utf-8") as f:
        for line in f:
            m = LINE.search(line)
            if not m:
                continue
            day, month, petrol, diesel = m.groups()
            mon = MONTHS.get(month[:3].lower())
            if mon:
                rows.append({"date": pd.Timestamp(YEAR, mon, int(day)),
                             "petrol": float(petrol.replace(",", "")),
                             "diesel": float(diesel.replace(",", ""))})
    if not rows:
        raise SystemExit("I could not read any rows. Each line needs a date like '02 October' and two prices.")
    new = pd.DataFrame(rows)
    if os.path.exists(CSV):
        old = pd.read_csv(CSV, parse_dates=["date"])
        new = pd.concat([old, new], ignore_index=True)
    new = new.drop_duplicates("date", keep="last").sort_values("date")
    new.to_csv(CSV, index=False, date_format="%Y-%m-%d")
    gaps = (new["date"].diff().dt.days.fillna(1) > 1).sum()
    print(f"Saved {len(new)} rows from {new['date'].min().date()} to {new['date'].max().date()} "
          f"({gaps} gaps) -> {CSV}")


if __name__ == "__main__":
    main()