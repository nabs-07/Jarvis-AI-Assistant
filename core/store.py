import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DB = os.path.join(_ROOT, "data", "jarvis.db")


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _conn():
    os.makedirs(os.path.dirname(_DB), exist_ok=True)
    con = sqlite3.connect(_DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute(
        "CREATE TABLE IF NOT EXISTS tasks ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, due TEXT, "
        "done INTEGER DEFAULT 0, notified INTEGER DEFAULT 0, created TEXT)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS memories ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, created TEXT)"
    )
    return con


# ---------------- tasks and reminders ----------------
def add_task(title, due=None):
    with closing(_conn()) as con, con:
        cur = con.execute(
            "INSERT INTO tasks (title, due, created) VALUES (?, ?, ?)", (title, due, _now())
        )
        return cur.lastrowid


def list_tasks():
    with closing(_conn()) as con:
        rows = con.execute(
            "SELECT id, title, due FROM tasks WHERE done = 0 ORDER BY due IS NULL, due, id"
        ).fetchall()
        return [dict(r) for r in rows]


def complete_task(query):
    """Mark the first pending task matching an id or part of its title as done."""
    query = str(query).strip()
    with closing(_conn()) as con, con:
        if query.isdigit():
            row = con.execute(
                "SELECT id, title FROM tasks WHERE done = 0 AND id = ?", (int(query),)
            ).fetchone()
        else:
            row = con.execute(
                "SELECT id, title FROM tasks WHERE done = 0 AND title LIKE ? ORDER BY id",
                (f"%{query}%",),
            ).fetchone()
        if row is None:
            return None
        con.execute("UPDATE tasks SET done = 1 WHERE id = ?", (row["id"],))
        return row["title"]


def pop_due_reminders():
    """Return titles of tasks whose time has come (and mark them as announced)."""
    with closing(_conn()) as con, con:
        rows = con.execute(
            "SELECT id, title FROM tasks WHERE done = 0 AND notified = 0 "
            "AND due IS NOT NULL AND due <= ?",
            (_now(),),
        ).fetchall()
        for r in rows:
            con.execute("UPDATE tasks SET notified = 1 WHERE id = ?", (r["id"],))
        return [r["title"] for r in rows]


# ---------------- long-term memory ----------------
def add_memory(text):
    text = str(text).strip()
    with closing(_conn()) as con, con:
        dup = con.execute(
            "SELECT id FROM memories WHERE lower(text) = lower(?)", (text,)
        ).fetchone()
        if dup is None:
            con.execute("INSERT INTO memories (text, created) VALUES (?, ?)", (text, _now()))


def list_memories():
    try:
        with closing(_conn()) as con:
            return [r["text"] for r in con.execute("SELECT text FROM memories ORDER BY id")]
    except Exception:
        return []


_STOP = {"the", "that", "and", "are", "was", "his", "her", "has", "have", "with",
         "for", "you", "your", "not", "but", "this", "about"}


def forget_memory(query):
    """Delete remembered facts that contain all the key words of the query.
    Returns how many were removed."""
    clean = re.sub(r"['\u2019]", "", str(query).lower())
    words = [w for w in re.findall(r"[a-z0-9]+", clean) if len(w) >= 3 and w not in _STOP]
    if not words:
        return 0
    removed = 0
    with closing(_conn()) as con, con:
        for row in con.execute("SELECT id, text FROM memories").fetchall():
            low = re.sub(r"['\u2019]", "", row["text"].lower())
            if all(w in low for w in words):
                con.execute("DELETE FROM memories WHERE id = ?", (row["id"],))
                removed += 1
    return removed


if __name__ == "__main__":
    print("PENDING TASKS")
    for t in list_tasks():
        print(f"  {t['id']}: {t['title']}  (due {t['due'] or 'no time'})")
    print("\nMEMORIES")
    for m in list_memories():
        print("  -", m)