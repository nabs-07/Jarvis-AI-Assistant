import re
import time

_pending = None   # the one action waiting for the user's spoken yes

YES_WORDS = {"yes", "yeah", "yep", "yup", "confirm", "confirmed", "proceed", "sure"}
YES_PHRASES = ("go ahead", "do it", "send it", "please do", "that is correct", "thats correct")
NO_WORDS = {"no", "nope", "not", "cancel", "stop", "dont", "abort", "wait", "negative", "wrong"}


def request(description, action, ttl=90):
    """Store an action. It only runs if the user then says yes."""
    global _pending
    _pending = {"description": description, "action": action,
                "expires": time.time() + ttl, "tries": 0}


def has_pending():
    global _pending
    if _pending is not None and time.time() > _pending["expires"]:
        _pending = None
    return _pending is not None


def prompt():
    """The exact words JARVIS says to ask for confirmation."""
    if not has_pending():
        return ""
    return f"I am ready to {_pending['description']}. Please say yes to confirm, or no to cancel."


def cancel():
    global _pending
    _pending = None


def _classify(text):
    t = re.sub(r"[^a-z ]", "", text.lower().replace("'", ""))
    words = t.split()
    if len(words) > 8:
        return "unclear"
    if any(w in NO_WORDS for w in words):
        return "no"                       # any doubt means no
    if any(w in YES_WORDS for w in words) or any(p in t for p in YES_PHRASES):
        return "yes"
    return "unclear"


def resolve(text):
    """Handle what the user said while an action is waiting.

    Returns (handled, message). If handled is False, nothing was waiting.
    """
    global _pending
    if not has_pending():
        return False, ""
    kind = _classify(text)
    if kind == "no":
        _pending = None
        return True, "Cancelled. Nothing was shared or sent."
    if kind == "yes":
        action = _pending["action"]
        _pending = None
        try:
            return True, action()
        except Exception as e:
            return True, f"That did not work: {str(e)[:200]}"
    _pending["tries"] += 1
    if _pending["tries"] >= 2:
        _pending = None
        return True, "I did not hear a clear yes, so I cancelled it. Nothing was shared or sent."
    return True, "Please say yes to confirm, or no to cancel."