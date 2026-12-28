import threading


def _run():
    try:
        from market_agent import data
        data.load_history("GC=F")
        data.load_history("PKR=X")
    except Exception:
        pass


def start():
    """Refresh the gold and dollar cache in the background, so the first gold question is fast."""
    threading.Thread(target=_run, daemon=True).start()