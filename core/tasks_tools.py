from datetime import datetime, timedelta

from core import store

SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "add_task",
            "description": (
                "Save a task or reminder. Include 'due' only if the user gave a time. "
                "Use the user's local time in the format YYYY-MM-DD HH:MM."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "due": {"type": "string", "description": "YYYY-MM-DD HH:MM, local time"},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "Read the user's pending tasks and reminders.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Mark a pending task as done.",
            "parameters": {
                "type": "object",
                "properties": {"task": {"type": "string", "description": "Task number or part of its title"}},
                "required": ["task"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": "Save a fact about the user for the long term, when they ask you to remember it.",
            "parameters": {
                "type": "object",
                "properties": {"fact": {"type": "string"}},
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forget",
            "description": "Delete remembered facts that contain the given text, when the user asks you to forget something.",
            "parameters": {
                "type": "object",
                "properties": {"fact": {"type": "string", "description": "Key words only, for example: Ahmed"}},
                "required": ["fact"],
            },
        },
    },
]


def _pretty(due):
    return datetime.strptime(due, "%Y-%m-%d %H:%M").strftime("%A %d %B at %I:%M %p")


def add_task(title, due=None):
    title = str(title).strip()
    if not title:
        return "There was no task to save."
    due_text = ""
    if due:
        try:
            d = datetime.strptime(str(due).strip(), "%Y-%m-%d %H:%M")
        except ValueError:
            return "The time was not in the format YYYY-MM-DD HH:MM, so nothing was saved. Ask the user for the time again."
        if d < datetime.now() - timedelta(minutes=1):
            return "That time is already in the past, so nothing was saved. Ask the user for a future time."
        due = d.strftime("%Y-%m-%d %H:%M")
        due_text = f", due {_pretty(due)}"
    else:
        due = None
    task_id = store.add_task(title, due)
    return f"Saved task {task_id}: {title}{due_text}."


def list_tasks():
    tasks = store.list_tasks()
    if not tasks:
        return "There are no pending tasks."
    lines = []
    for t in tasks:
        when = f" (due {_pretty(t['due'])})" if t["due"] else ""
        lines.append(f"{t['id']}: {t['title']}{when}")
    return "Pending tasks: " + "; ".join(lines)


def complete_task(task):
    title = store.complete_task(task)
    if title is None:
        return f"I could not find a pending task matching '{task}'."
    return f"Marked as done: {title}."


def remember(fact):
    fact = str(fact).strip()
    if not fact:
        return "There was nothing to remember."
    store.add_memory(fact)
    return f"Saved to long-term memory: {fact}."


def forget(fact):
    n = store.forget_memory(fact)
    if n == 0:
        known = store.list_memories()
        listing = "; ".join(known) if known else "nothing"
        return f"Nothing matched '{fact}'. Currently remembered: {listing}."
    return f"Deleted {n} remembered item(s) matching '{fact}'."



FUNCS = {
    "add_task": add_task,
    "list_tasks": list_tasks,
    "complete_task": complete_task,
    "remember": remember,
    "forget": forget,
}