import json
import inspect
import os
import re
import shutil
import subprocess
import time
import webbrowser
from core import control
from datetime import datetime
from urllib.parse import quote_plus

import psutil
import requests

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LOG = os.path.join(_ROOT, "logs", "actions.log")

# Optional hooks, set by the voice worker so the interface can react
on_start = None    # called just before an action runs
on_action = None   # called with a short text after an action finished
QUICK_TOOLS = set()   # fast actions that need no "One moment" filler

DIRECT_REPLY = {   # tools whose own sentence is spoken as the answer (no second AI call)
    "look_at_screen"
    "send_email", "save_contact"
    "set_volume", "media_control", "get_battery", "open_app",
    "get_gold_rate", "get_market_quote",
    "add_task", "list_tasks", "complete_task", "remember", "forget",
    "lock_screen", "share_file_by_email",
}

# The only apps JARVIS is allowed to open
APPS = {
    "chrome": {"title": "Google Chrome", "file": "chrome", "procs": ["chrome.exe"]},
    "edge": {"title": "Microsoft Edge", "file": "msedge", "procs": ["msedge.exe"]},
    "notepad": {"title": "Notepad", "file": "notepad", "procs": ["notepad.exe"]},
    "calculator": {
        "title": "Calculator", "file": "calc",
        "procs": ["calculatorapp.exe", "calculator.exe", "calc.exe"],
    },
    "paint": {"title": "Paint", "file": "mspaint", "procs": ["mspaint.exe"]},
    "word": {"title": "Microsoft Word", "file": "winword", "procs": ["winword.exe"]},
    "excel": {"title": "Microsoft Excel", "file": "excel", "procs": ["excel.exe"]},
    "powerpoint": {"title": "Microsoft PowerPoint", "file": "powerpnt", "procs": ["powerpnt.exe"]},
    "vs code": {"title": "Visual Studio Code", "cmd": "code", "procs": ["code.exe"]},
    "file explorer": {"title": "File Explorer", "file": "explorer", "procs": []},
    "settings": {"title": "Windows Settings", "file": "ms-settings:", "procs": ["systemsettings.exe"]},
    "task manager": {"title": "Task Manager", "file": "taskmgr", "procs": ["taskmgr.exe"]},
    "command prompt": {"title": "Command Prompt", "file": "cmd", "procs": []},
}

SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open an application on the user's Windows laptop.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "enum": list(APPS)}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_website",
            "description": "Open a website address in the default web browser.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "Full web address, e.g. https://www.youtube.com"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": "Open a Google search for a query in the browser. The results are only shown in the browser; they cannot be read back.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "play_youtube",
            "description": "Find a song or video on YouTube and open it so it starts playing in the browser. Use skip=1 to play the next result if the user wants a different one.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Song or video to play, e.g. 'Believer Imagine Dragons'"},
                    "skip": {"type": "integer", "description": "0 for the first result, 1 for the next one, and so on"},
                },
                "required": ["query"],
            },
        },
    },
]


def _running(proc_names):
    wanted = set(proc_names)
    for p in psutil.process_iter(["name"]):
        name = p.info.get("name")
        if name and name.lower() in wanted:
            return True
    return False


def open_app(name):
    app = APPS.get(str(name).lower().strip())
    if not app:
        return f"'{name}' is not in my list of apps I am allowed to open."
    title = app["title"]
    try:
        if "cmd" in app:
            path = shutil.which(app["cmd"])
            if not path:
                return f"Could not open {title}: it is not installed or not on the path."
            subprocess.Popen(["cmd", "/c", path], creationflags=0x08000000)  # no console flash
        else:
            os.startfile(app["file"])
    except Exception as e:
        return f"Could not open {title}: {e}"

    if not app["procs"]:
        return f"Sent the command to open {title}. I cannot confirm it from here."
    deadline = time.time() + 6
    while time.time() < deadline:
        if _running(app["procs"]):
            return f"Opened {title} and confirmed that it is running."
        time.sleep(0.5)
    return f"Sent the command to open {title}, but I could not confirm that it started."


def open_website(url):
    url = str(url).strip()
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    if " " in url or "." not in url:
        return "That does not look like a valid web address."
    if webbrowser.open(url):
        return f"Opened {url} in the default browser."
    return f"I could not open {url}."


def search_web(query):
    query = str(query).strip()
    if not query:
        return "There was nothing to search for."
    url = "https://www.google.com/search?q=" + quote_plus(query)
    if webbrowser.open(url):
        return f"Opened a Google search for '{query}' in the browser. I cannot read the results myself yet."
    return "I could not open the browser."


_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def play_youtube(query, skip=0):
    query = str(query).strip()
    if not query:
        return "There was nothing to play."
    try:
        skip = max(0, int(skip))
    except (TypeError, ValueError):
        skip = 0

    search_url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
    try:
        html = requests.get(
            search_url,
            headers={"User-Agent": _UA, "Accept-Language": "en-US,en;q=0.9"},
            timeout=8,
        ).text
        ids = []
        for m in re.finditer(r'"videoId":"([\w-]{11})"', html):
            if m.group(1) not in ids:
                ids.append(m.group(1))
    except Exception:
        ids = []

    if len(ids) <= skip:
        webbrowser.open(search_url)
        return (
            f"I could not pick a video for '{query}', so I opened the YouTube search "
            "results instead. The user will need to click a video."
        )

    video_id = ids[skip]
    title = ""
    pos = html.find(f'"videoId":"{video_id}"')
    if pos >= 0:
        t = re.search(r'"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', html[pos:pos + 1500])
        if t:
            try:
                title = json.loads('"' + t.group(1) + '"')
            except ValueError:
                title = t.group(1)

    if not webbrowser.open("https://www.youtube.com/watch?v=" + video_id):
        return "I could not open the browser."
    which = "top" if skip == 0 else f"number {skip + 1}"
    named = f": {title}" if title else ""
    return (
        f"Opened the {which} YouTube result for '{query}'{named}. "
        "I cannot confirm from here that playback has started."
    )


_FUNCS = {
    "open_app": open_app,
    "open_website": open_website,
    "search_web": search_web,
    "play_youtube": play_youtube,
}

from core import tasks_tools  # noqa: E402

SCHEMAS.extend(tasks_tools.SCHEMAS)
_FUNCS.update(tasks_tools.FUNCS)

from core import weather  # noqa: E402

SCHEMAS.extend(weather.SCHEMAS)
_FUNCS.update(weather.FUNCS)

from core import news  # noqa: E402

SCHEMAS.extend(news.SCHEMAS)
_FUNCS.update(news.FUNCS)
from core import office_tools  # noqa: E402

SCHEMAS.extend(office_tools.SCHEMAS)
_FUNCS.update(office_tools.FUNCS)
from core import sharing_tools  # noqa: E402

SCHEMAS.extend(sharing_tools.SCHEMAS)
_FUNCS.update(sharing_tools.FUNCS)
from core import email_tools  # noqa: E402
from core import screen_tools  # noqa: E402
SCHEMAS.extend(screen_tools.SCHEMAS)
_FUNCS.update(screen_tools.FUNCS)
SCHEMAS.extend(email_tools.SCHEMAS)
_FUNCS.update(email_tools.FUNCS)
from core import pc_tools  # noqa: E402

SCHEMAS.extend(pc_tools.SCHEMAS)
_FUNCS.update(pc_tools.FUNCS)
QUICK_TOOLS.update(pc_tools.QUICK)

from core import market_tools  # noqa: E402

SCHEMAS.extend(market_tools.SCHEMAS)
_FUNCS.update(market_tools.FUNCS)
def _log(name, args, result):
    try:
        os.makedirs(os.path.dirname(_LOG), exist_ok=True)
        with open(_LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} | {name} | {json.dumps(args)} | {result}\n")
    except Exception:
        pass


def run(name, args):
    """Run one tool by name and return a plain-text result for the AI to report."""
    if control.stopped():
        return "The user pressed stop, so that action was not run."
    if on_start and name not in QUICK_TOOLS:
        on_start(name)
    func = _FUNCS.get(name)
    if func is None:
        result = f"There is no tool called {name}."
    else:
        try:
            allowed = inspect.signature(func).parameters
            clean = {k: v for k, v in (args or {}).items() if k in allowed}  # ignore extra arguments
            result = func(**clean)
        except TypeError as e:
            result = f"The tool was called with invalid arguments: {e}"
        except Exception as e:
            result = f"The action failed: {e}"
    _log(name, args, result)
    if on_action:
        on_action(f"Action {name}: {result}")
    return result


if __name__ == "__main__":
    print(run("play_youtube", {"query": "Believer Imagine Dragons"}))