import json
import os
import re
import time

from core import config, deck_design

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REGISTRY = os.path.join(_ROOT, "data", "created_files.json")
_recent = {}   # request key -> (time, file name), to stop accidental duplicates


# ---------------- helpers ----------------
def _safe_base(name, default):
    base = re.sub(r"\.(xlsx|pptx)$", "", str(name or "").strip(), flags=re.I)
    base = re.sub(r"[^A-Za-z0-9 ._-]", "", base).strip(" .")
    return (base or default)[:60]


def _unique_path(base, ext):
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    path = os.path.join(config.OUTPUT_DIR, base + ext)
    n = 2
    while os.path.exists(path):          # never overwrite an existing file
        path = os.path.join(config.OUTPUT_DIR, f"{base} ({n}){ext}")
        n += 1
    return path


def _recently_created(key, window=120):
    entry = _recent.get(key)
    if entry and time.time() - entry[0] < window:
        return entry[1]
    return None


def _mark_created(key, path):
    _recent[key] = (time.time(), os.path.basename(path))


def _load_registry():
    try:
        with open(_REGISTRY, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _register(path, kind):
    items = _load_registry()
    items.append({"path": path, "name": os.path.basename(path), "kind": kind, "time": time.time()})
    try:
        os.makedirs(os.path.dirname(_REGISTRY), exist_ok=True)
        with open(_REGISTRY, "w", encoding="utf-8") as f:
            json.dump(items[-50:], f)
    except Exception:
        pass


def _is_inside_output(path):
    try:
        out = os.path.abspath(config.OUTPUT_DIR)
        return os.path.commonpath([out, os.path.abspath(path)]) == out
    except ValueError:
        return False


def _open(path):
    try:
        os.startfile(path)
        return True
    except Exception:
        return False


# ---------------- Excel ----------------
def _cell(v):
    if v is None:
        return None
    s = str(v).strip()
    if s.startswith("="):
        if re.search(r"hyperlink|webservice|dde|exec|cmd|\|", s, re.I):
            return s.replace("=", "", 1)      # refuse risky formulas, keep as text
        return s
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


def create_excel(filename="", columns=None, rows=None, sheet_title="", open_after=False):
    try:
        from openpyxl import Workbook, load_workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        return "The openpyxl library is not installed, so I cannot create Excel files yet."

    cols = [str(c).strip() for c in (columns or []) if str(c).strip()][:20]
    if not cols:
        return "No column names were given, so nothing was created."
    data = [list(r) for r in (rows or []) if isinstance(r, (list, tuple))][:200]

    key = "xls|" + "|".join(cols).lower()
    earlier = _recently_created(key)
    if earlier:
        return f"I already created {earlier} a moment ago with those columns, so I did not make another copy."

    wb = Workbook()
    ws = wb.active
    title = re.sub(r"[\\/*?:\[\]]", "", str(sheet_title or "")).strip() or "Sheet1"
    ws.title = title[:31]

    head_fill = PatternFill("solid", fgColor="0B2E45")
    head_font = Font(bold=True, color="00E5FF", size=12)
    side = Side(style="thin", color="1F5F7A")
    border = Border(left=side, right=side, top=side, bottom=side)

    ws.append(cols)
    for c in ws[1]:
        c.fill, c.font, c.border = head_fill, head_font, border
        c.alignment = Alignment(horizontal="center", vertical="center")
    for r in data:
        vals = [_cell(v) for v in r[: len(cols)]]
        vals += [None] * (len(cols) - len(vals))
        ws.append(vals)
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.border = border
    for i, col in enumerate(ws.columns, 1):
        longest = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[get_column_letter(i)].width = min(max(longest + 3, 12), 50)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    base = _safe_base(filename, "JARVIS sheet")
    path = _unique_path(base, ".xlsx")
    try:
        wb.save(path)
        check = load_workbook(path).active          # read it back to verify
        if check.max_column != len(cols) or check.max_row != len(data) + 1:
            return "I saved the file but the check did not match what I intended, so please do not trust it."
    except Exception as e:
        return f"I could not create the Excel file: {e}"

    _register(path, "excel")
    _mark_created(key, path)
    msg = (
        f"Created {os.path.basename(path)} in the JARVIS folder inside Downloads, "
        f"with {len(cols)} columns ({', '.join(cols)}) and {len(data)} data rows."
    )
    if open_after:
        msg += " I sent the command to open it." if _open(path) else " I could not open it."
    return msg


# ---------------- PowerPoint ----------------
def _truthy(v):
    return str(v).strip().lower() in ("true", "1", "yes")


def create_presentation(topic="", slide_count=10, filename="", style="", images=False, open_after=False):
    topic = str(topic or "").strip()
    if not topic:
        return "No topic was given, so nothing was created."
    try:
        import pptx  # noqa: F401
    except ImportError:
        return "The python-pptx library is not installed, so I cannot create presentations yet."
    try:
        n = max(6, min(12, int(slide_count or 10)))
    except (TypeError, ValueError):
        n = 10
    style = str(style or "").strip()
    want_images = _truthy(images)

    key = f"ppt|{topic.lower()}|{n}|{style.lower()}|{want_images}"
    earlier = _recently_created(key)
    if earlier:
        return f"I already created {earlier} a moment ago with those wishes, so I did not make another copy."

    base = _safe_base(filename or topic, "JARVIS presentation")
    path = _unique_path(base, ".pptx")
    try:
        built, n_img, style_name, _title = deck_design.make_deck(path, topic, n - 4, style, want_images)
        from pptx import Presentation
        if len(Presentation(path).slides) != built:      # read it back to verify
            return "I saved the presentation but the check did not match what I intended, so please do not trust it."
    except Exception as e:
        if os.path.exists(path):
            try:
                os.remove(path)          # remove only the half-built file this attempt just made
            except OSError:
                pass
        return f"I could not create the presentation: {e}"

    _register(path, "powerpoint")
    _mark_created(key, path)
    pics = ""
    if want_images:
        if not deck_design.images_available():
            pics = " I added no pictures, because no Pixabay key is set in the .env file."
        elif n_img == 0:
            pics = " I could not find pictures this time."
        else:
            pics = f" It includes {n_img} pictures from Pixabay, matched by keyword, so some may fit better than others."
    msg = (
        f"Created the presentation {os.path.basename(path)} ({style_name} style) with {built} slides in "
        "the JARVIS folder inside Downloads, with a clickable agenda and speaker notes."
        f"{pics} The content was written by the AI, so the facts should be checked before presenting."
    )
    if open_after:
        msg += " I sent the command to open it." if _open(path) else " I could not open it."
    return msg


# ---------------- opening a file JARVIS made ----------------
def open_created_file(name="last"):
    items = [i for i in _load_registry() if os.path.exists(i["path"])]
    if not items:
        return "I have not created any files that I can find."
    q = str(name or "last").lower().strip()
    if q in ("", "last", "latest", "it", "that", "this", "file", "the file"):
        pick = items[-1]
    else:
        matches = [i for i in items if q in i["name"].lower() or q in i["kind"]]
        pick = matches[-1] if matches else None
    if pick is None:
        return f"I could not find a file of mine matching '{name}'."
    if not _is_inside_output(pick["path"]):
        return "That file is outside my folder, so I will not open it."
    if _open(pick["path"]):
        return f"Sent the command to open {pick['name']}."
    return f"I could not open {pick['name']}."


# ---------------- tool definitions ----------------
SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "create_excel",
            "description": (
                "Create an Excel workbook with the given column names and optional example rows, "
                "saved in the JARVIS folder inside Downloads. Do not open it unless the user asks."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "File name without extension"},
                    "columns": {"type": "array", "items": {"type": "string"}},
                    "rows": {
                        "type": "array",
                        "description": "Optional example rows, each a list of strings. At most about 10.",
                        "items": {"type": "array", "items": {"type": "string"}},
                    },
                    "sheet_title": {"type": "string"},
                    "open_after": {"type": "boolean", "description": "True only if the user asked to open it"},
                },
                "required": ["filename", "columns"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_presentation",
            "description": (
                "Create a PowerPoint presentation on a topic (clickable agenda, content slides, "
                "takeaways, closing slide), saved in the JARVIS folder inside Downloads. The design "
                "follows the user's wishes. Do not open it unless the user asks."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                    "slide_count": {"type": "integer", "description": "Total slides, 6 to 12, default 10"},
                    "filename": {"type": "string", "description": "Optional file name without extension"},
                    "style": {
                        "type": "string",
                        "description": (
                            "The user's design wishes in their own words, for example "
                            "'comic theme, multicolor, fun images'. Empty if they gave none."
                        ),
                    },
                    "images": {"type": "boolean", "description": "True if the user asks for pictures or images"},
                    "open_after": {"type": "boolean", "description": "True only if the user asked to open it"},
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_created_file",
            "description": (
                "Open a file JARVIS created earlier. Use 'last' for the most recent one, or part "
                "of its name, or 'excel' / 'powerpoint'."
            ),
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": [],
            },
        },
    },
]

FUNCS = {
    "create_excel": create_excel,
    "create_presentation": create_presentation,
    "open_created_file": open_created_file,
}


if __name__ == "__main__":
    print(create_presentation("Importance of Gaming", 6, "", "comic theme, multicolor, fun images", True))