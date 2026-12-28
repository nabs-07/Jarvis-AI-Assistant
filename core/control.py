import re
import threading

_stop = threading.Event()
_paused = threading.Event()
_finish = threading.Event()   # set by the mic button: "I have finished talking"

STOP_PHRASES = {
    "stop", "stop it", "stop that", "stop talking", "cancel", "cancel that", "never mind",
    "nevermind", "abort", "enough", "thats enough", "be quiet", "quiet", "stop everything",
}


def request_stop():
    """Stop everything now: cut off speech, drop any action waiting for a yes, flag running work."""
    _stop.set()
    try:
        from core import confirm, tts
        tts.stop()
        confirm.cancel()
    except Exception:
        pass


def stopped():
    return _stop.is_set()


def clear():
    _stop.clear()


def request_finish():
    """The user pressed the mic button while JARVIS was listening: stop listening and process now."""
    _finish.set()


def finish_requested():
    return _finish.is_set()


def clear_finish():
    _finish.clear()


def is_paused():
    return _paused.is_set()


def toggle_pause():
    """Switch listening on or off. Returns True if it is now paused."""
    if _paused.is_set():
        _paused.clear()
        return False
    _paused.set()
    return True


def is_stop_phrase(text):
    t = re.sub(r"[^a-z ]", "", str(text).lower().replace("'", ""))
    t = re.sub(r"\bjarvis\b", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t in STOP_PHRASES