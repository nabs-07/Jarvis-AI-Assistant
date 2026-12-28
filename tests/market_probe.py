import yfinance as yf

SYMBOLS = {
    "Gold futures (USD/oz)": "GC=F",
    "USD to PKR": "PKR=X",
    "Brent crude (USD/barrel)": "BZ=F",
    "KSE-100 index": "^KSE",
    "OGDC (PSX)": "OGDC.KA",
    "Apple (control test)": "AAPL",
}

for name, sym in SYMBOLS.items():
    try:
        df = yf.Ticker(sym).history(period="3mo")
        if df.empty:
            
            print(f"{name:26} {sym:9} NO DATA")
            continue
        last = df["Close"].iloc[-1]
        print(f"{name:26} {sym:9} rows={len(df):3}  last={last:,.2f}  on {df.index[-1].date()}")
    except Exception as e:
        print(f"{name:26} {sym:9} ERROR {str(e)[:80]}")