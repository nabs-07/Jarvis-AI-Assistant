import re

_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
_DIGITS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
           "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
_COMMON = {"gmail.com", "outlook.com", "yahoo.com", "hotmail.com", "icloud.com"}


def parse(text):
    """Turn a spoken or typed address ('abc at gmail dot com') into 'abc@gmail.com'. None if not valid."""
    t = str(text or "").lower().strip()
    if not t:
        return None
    t = re.sub(r"\bat the rate( of)?\b|\bat sign\b", "@", t)
    if "@" not in t:
        t = re.sub(r"\s+at\s+", "@", t)
    t = re.sub(r"\s*\bdot\b\s*", ".", t)
    t = re.sub(r"\bunder ?score\b", "_", t)
    t = re.sub(r"\b(dash|hyphen)\b", "-", t)
    t = re.sub(r"\b(" + "|".join(_DIGITS) + r")\b", lambda m: _DIGITS[m.group(1)], t)
    t = re.sub(r"\s+", "", t).strip(".,;:!?")
    return t if _EMAIL.match(t) else None


def spell(email):
    """How JARVIS reads an address back, so a misheard letter can be caught."""
    local, _, domain = email.partition("@")
    names = {".": "dot", "_": "underscore", "-": "dash", "+": "plus"}

    def letters(s):
        return " ".join(names.get(c, c) for c in s)

    dom = domain.replace(".", " dot ") if domain in _COMMON else letters(domain)
    return f"{letters(local)} at {dom}"