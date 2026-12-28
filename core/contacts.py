import json
import os
import re
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_FILE = os.path.join(_ROOT, "data", "contacts.json")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def _load():
    try:
        with open(_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(d):
    os.makedirs(os.path.dirname(_FILE), exist_ok=True)
    with open(_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)


def add(name, email):
    name, email = name.strip().lower(), email.strip()
    if not name or not _EMAIL.match(email):
        raise ValueError("That is not a valid name and email address.")
    d = _load()
    d[name] = email
    _save(d)


def remove(name):
    d = _load()
    d.pop(name.strip().lower(), None)
    _save(d)


def all_contacts():
    return _load()


def find(name):
    """Return a list of (name, email) matches for a spoken name."""
    q = str(name or "").strip().lower()
    d = _load()
    if q in d:
        return [(q, d[q])]
    return [(k, v) for k, v in d.items() if q and (q in k or k.split()[0] == q)]


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["add"] and len(args) == 3:
        add(args[1], args[2])
        print(f"Saved {args[1]} -> {args[2]}")
    elif args[:1] == ["remove"] and len(args) == 2:
        remove(args[1])
        print(f"Removed {args[1]}")
    elif args[:1] == ["list"]:
        for k, v in all_contacts().items():
            print(f"{k} -> {v}")
    else:
        print('Usage:\n  python -m core.contacts add "Ahmed" ahmed@example.com\n'
              '  python -m core.contacts remove "Ahmed"\n  python -m core.contacts list')