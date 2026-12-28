import requests
import yfinance as yf

CANDIDATES = ["^KSE100", "KSE100.KA", "^KSE.KA", "PSO.KA", "HUBC.KA", "ENGRO.KA",
              "LUCK.KA", "MEBL.KA", "FFC.KA", "UBL.KA"]

for sym in CANDIDATES:
    try:
        df = yf.Ticker(sym).history(period="3mo")
        if df.empty:
            print(f"{sym:10} NO DATA")
        else:
            print(f"{sym:10} rows={len(df):3}  last={df['Close'].iloc[-1]:,.2f}  on {df.index[-1].date()}")
    except Exception as e:
        print(f"{sym:10} ERROR {str(e)[:70]}")

print("\nStooq test for the KSE-100 index:")
try:
    r = requests.get("https://stooq.com/q/d/l/?s=%5Ekse&i=d", timeout=10)
    print(r.status_code, r.text[:200].replace("\n", " | "))
except Exception as e:
    print("ERROR", str(e)[:100])