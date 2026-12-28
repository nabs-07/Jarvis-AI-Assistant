import io
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from dotenv import load_dotenv

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_ROOT, ".env"))
_CACHE_FILE = os.path.join(_ROOT, "data", "pixabay_cache.json")

# Fonts that every Windows laptop has
FONTS = [
    "Segoe UI", "Arial", "Arial Black", "Comic Sans MS", "Impact", "Georgia",
    "Trebuchet MS", "Verdana", "Calibri", "Consolas", "Tahoma", "Courier New",
]
DEFAULT_PALETTE = ["00B8D9", "FF6B6B", "FFC857", "6BCB77", "9D4EDD"]
BOOM_WORDS = ["WOW!", "POW!", "BAM!", "ZAP!"]


# ---------------- colour helpers ----------------
def _hex(c, default):
    s = str(c or "").strip().lstrip("#")
    return s.upper() if re.fullmatch(r"[0-9a-fA-F]{6}", s) else default


def _chan(h):
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _lum(h):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = _chan(h)
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _readable(preferred, bg):
    """A text colour that is easy to read on the given background."""
    if preferred and _contrast(preferred, bg) >= 4.5:
        return preferred
    return "111111" if _contrast("111111", bg) >= _contrast("FFFFFF", bg) else "FFFFFF"


def _mix(a, b, t):
    return "".join(f"{round(x * (1 - t) + y * t):02X}" for x, y in zip(_chan(a), _chan(b)))


def _style(raw):
    """Turn the AI's design suggestion into safe, readable settings."""
    raw = raw if isinstance(raw, dict) else {}
    name = str(raw.get("name", "")).lower()
    if "comic" in name or "cartoon" in name:
        kind = "comic"
    elif any(k in name for k in ("play", "fun", "color", "colour", "nature", "retro", "kid", "pop", "bright")):
        kind = "blobs"
    else:
        kind = "clean"
    bg = _hex(raw.get("background"), "0B1220")
    pal = [c for c in (_hex(c, None) for c in (raw.get("palette") or [])) if c]
    pal = (pal + [c for c in DEFAULT_PALETTE if c not in pal])[:6]
    card = "FFFFFF" if _lum(bg) > 0.5 else _mix(bg, "FFFFFF", 0.10)
    pref = _hex(raw.get("text"), None)
    font_t = raw.get("title_font") if raw.get("title_font") in FONTS else ("Comic Sans MS" if kind == "comic" else "Segoe UI")
    font_b = raw.get("body_font") if raw.get("body_font") in FONTS else ("Comic Sans MS" if kind == "comic" else "Segoe UI")
    text_bg = _readable(pref, bg)
    return {
        "kind": kind,
        "name": str(raw.get("name") or kind)[:30],
        "bg": bg,
        "card": card,
        "pal": pal,
        "text_bg": text_bg,
        "text_card": _readable(pref, card),
        "muted": _mix(text_bg, bg, 0.45),
        "outline": "111111" if kind == "comic" else pal[0],
        "line_w": 3.0 if kind == "comic" else 1.25,
        "shadow": kind == "comic",
        "font_t": font_t,
        "font_b": font_b,
    }


# ---------------- AI: content plus design plan ----------------
def _parse_json(text):
    text = re.sub(r"```(?:json)?", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON found in the answer")
    raw = text[start:end + 1]
    try:
        return json.loads(raw)
    except ValueError:
        return json.loads(re.sub(r",\s*([}\]])", r"\1", raw))


def plan(topic, content_count, style_text, want_images):
    from core import brain, config

    client = brain._get_client().with_options(timeout=60.0)
    p = config.PROVIDERS[config.BRAIN_PROVIDER]
    design = style_text.strip() or "a clean, modern design that suits the topic"
    img_rule = (
        'Every slide also has "image_query": 1 to 3 plain English words for a picture search '
        "(for example 'video game controller'); never use names of people, brands or characters. "
        if want_images else ""
    )
    prompt = (
        f"Write a presentation about: {topic}\n"
        f"The user's design wishes: {design}\n"
        "Return ONLY a JSON object with this shape:\n"
        '{"title": "...", "subtitle": "...", '
        '"style": {"name": "one or two words, e.g. comic, neon, nature, retro, minimal", '
        '"background": "#RRGGBB", "palette": ["#RRGGBB", "..."], "text": "#RRGGBB", '
        '"title_font": "...", "body_font": "..."}, '
        '"slides": [{"title": "...", "bullets": ["..."], "notes": "...", "image_query": "..."}], '
        '"takeaways": ["..."]}\n'
        f"Rules: exactly {content_count} items in slides; slide titles at most 6 words; 3 to 5 bullets "
        "per slide, each at most 14 words; notes are 2 short sentences of speaker notes; 3 or 4 "
        "takeaways, one short sentence each. Be factual; do not invent statistics, names, dates or "
        "quotes. The style must follow the user's design wishes: palette of 4 to 6 vivid colours "
        "if they want multicolour; background and text colours must contrast strongly. Fonts must "
        f"be chosen from: {', '.join(FONTS)}. {img_rule}"
    )
    kwargs = dict(
        model=p["model"],
        messages=[
            {"role": "system", "content": "You write accurate presentation content and a matching design plan as JSON."},
            {"role": "user", "content": prompt},
        ],
        max_tokens=4000,
        temperature=0.5,
        extra_body=p.get("extra"),
    )
    last = None
    for _ in range(2):
        try:
            try:
                resp = client.chat.completions.create(response_format={"type": "json_object"}, **kwargs)
            except Exception:
                resp = client.chat.completions.create(**kwargs)
            return _normalise(_parse_json(resp.choices[0].message.content or ""), topic, content_count)
        except Exception as e:
            last = e
    raise ValueError(f"the AI's answer could not be read ({last})")


def _normalise(data, topic, content_count):
    slides = []
    for s in data.get("slides", [])[:content_count]:
        title = str(s.get("title", "")).strip()[:70]
        bullets = [str(b).strip()[:130] for b in s.get("bullets", []) if str(b).strip()][:5]
        if title and bullets:
            slides.append({
                "title": title,
                "bullets": bullets,
                "notes": str(s.get("notes", "")).strip(),
                "image_query": str(s.get("image_query", "")).strip()[:40],
            })
    if len(slides) < min(3, content_count):
        raise ValueError("the AI did not return enough usable slides")
    return {
        "title": str(data.get("title") or topic).strip()[:80],
        "subtitle": str(data.get("subtitle") or "").strip()[:140],
        "style": _style(data.get("style")),
        "slides": slides,
        "takeaways": [str(t).strip()[:140] for t in data.get("takeaways", []) if str(t).strip()][:4],
    }


# ---------------- pictures from Pixabay ----------------
def images_available():
    return bool(os.getenv("PIXABAY_API_KEY"))


def _load_cache():
    try:
        with open(_CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_cache(cache):
    try:
        os.makedirs(os.path.dirname(_CACHE_FILE), exist_ok=True)
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f)
    except Exception:
        pass


def _find_image(query, kind):
    """Return (bytes, width, height) for the best match, or None."""
    key = os.getenv("PIXABAY_API_KEY")
    if not key or not query:
        return None
    cache = _load_cache()
    ck = f"{kind}|{query.lower()}"
    entry = cache.get(ck)
    if entry and time.time() - entry["t"] < 24 * 3600:       # Pixabay asks us to cache for 24 h
        hit = entry["hit"]
    else:
        hit = None
        for image_type in (kind, "all"):
            r = requests.get(
                "https://pixabay.com/api/",
                params={"key": key, "q": query, "image_type": image_type,
                        "safesearch": "true", "per_page": 5, "order": "popular"},
                timeout=8,
            )
            r.raise_for_status()
            hits = r.json().get("hits") or []
            if hits:
                h = hits[0]
                hit = {"url": h["webformatURL"], "w": h["webformatWidth"], "h": h["webformatHeight"]}
                break
        cache[ck] = {"t": time.time(), "hit": hit}
        _save_cache(cache)
    if not hit:
        return None
    data = requests.get(hit["url"], timeout=10).content        # download, never hotlink
    return (data, hit["w"], hit["h"]) if len(data) > 1000 else None


def _fetch_images(slides, style_kind):
    kind = "illustration" if style_kind in ("comic", "blobs") else "photo"

    def one(item):
        try:
            return _find_image(item["image_query"], kind)
        except Exception as e:
            print(f"[images] {e}", flush=True)
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, slides))
    return {i: r for i, r in enumerate(results) if r}


# ---------------- building the deck ----------------
def build_deck(path, o, images):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    st = o["style"]
    kind, pal = st["kind"], st["pal"]
    RECT, OVAL, ROUND = MSO_SHAPE.RECTANGLE, MSO_SHAPE.OVAL, MSO_SHAPE.ROUNDED_RECTANGLE

    def rgb(h):
        return RGBColor.from_string(h)

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    def new_slide():
        s = prs.slides.add_slide(blank)
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = rgb(st["bg"])
        return s

    def text(slide, txt, l, t, w, h, size=20, bold=False, color=None, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP, font=None):
        tb = slide.shapes.add_textbox(Inches(l), Inches(t), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        p = tf.paragraphs[0]
        p.alignment = align
        r = p.add_run()
        r.text = txt
        r.font.size, r.font.bold = Pt(size), bold
        r.font.color.rgb = rgb(color or st["text_bg"])
        r.font.name = font or st["font_b"]
        return tb

    def box(slide, l, t, w, h, fill=None, line="auto", shape=ROUND, shadow=False, radius=0.08):
        if line == "auto":
            line = st["outline"]
        if shadow and st["shadow"]:
            sh0 = slide.shapes.add_shape(shape, Inches(l + 0.1), Inches(t + 0.1), Inches(w), Inches(h))
            sh0.fill.solid()
            sh0.fill.fore_color.rgb = rgb(st["outline"])
            sh0.line.fill.background()
            sh0.shadow.inherit = False
            if shape == ROUND:
                sh0.adjustments[0] = radius
        sh = slide.shapes.add_shape(shape, Inches(l), Inches(t), Inches(w), Inches(h))
        if fill is None:
            sh.fill.background()
        else:
            sh.fill.solid()
            sh.fill.fore_color.rgb = rgb(fill)
        if line is None:
            sh.line.fill.background()
        else:
            sh.line.color.rgb = rgb(line)
            sh.line.width = Pt(st["line_w"])
        sh.shadow.inherit = False
        if shape == ROUND:
            sh.adjustments[0] = radius
        return sh

    def label(sh, txt, size=16, color=None, bold=False, align=PP_ALIGN.CENTER, font=None):
        tf = sh.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = align
        r = p.add_run()
        r.text = txt
        r.font.size, r.font.bold = Pt(size), bold
        r.font.color.rgb = rgb(color or st["text_card"])
        r.font.name = font or st["font_b"]

    def title_text(slide, txt, size=30):
        text(slide, txt, 0.75, 0.4, 9.7, 1.1, size=size, bold=True, anchor=MSO_ANCHOR.MIDDLE,
             color=st["text_bg"], font=st["font_t"])

    def decorate(slide, idx):
        accent = pal[idx % len(pal)]
        if kind == "comic":
            box(slide, 0, 0, 13.333, 0.22, fill=accent, shape=RECT)
            dot = _mix(accent, st["bg"], 0.55)
            for r in range(3):
                for c in range(7):
                    box(slide, 10.7 + c * 0.3, 0.5 + r * 0.3, 0.14, 0.14, fill=dot, line=None, shape=OVAL)
        elif kind == "blobs":
            box(slide, 11.9, -1.1, 2.4, 2.4, fill=accent, line=None, shape=OVAL)
            box(slide, -0.9, 6.0, 2.3, 2.3, fill=pal[(idx + 1) % len(pal)], line=None, shape=OVAL)
        else:
            box(slide, 0.5, 0.55, 0.08, 0.8, fill=accent, line=None, shape=RECT)

    def underline(slide, accent):
        box(slide, 0.75, 1.5, 1.8, 0.07, fill=accent, shape=RECT, line=None if kind != "comic" else "auto")

    def home_button(slide, target_list, accent):
        b = box(slide, 0.6, 6.85, 1.7, 0.45, fill=accent, radius=0.3)
        label(b, "< Agenda", size=12, color=_readable(None, accent), bold=True)
        target_list.append(b)

    content = o["slides"]
    total = len(content) + 4
    to_agenda = []   # buttons that jump back to the agenda
    boom = BOOM_WORDS

    # 1. title slide
    s1 = new_slide()
    if kind == "comic":
        box(s1, 0, 0, 13.333, 0.3, fill=pal[0], shape=RECT)
        for r in range(4):
            for c in range(9):
                box(s1, 0.6 + c * 0.32, 5.9 + r * 0.32, 0.15, 0.15,
                    fill=_mix(pal[1 % len(pal)], st["bg"], 0.5), line=None, shape=OVAL)
        star = box(s1, 8.8, 0.9, 4.1, 4.1, fill=pal[1 % len(pal)], shape=MSO_SHAPE.EXPLOSION1)
        label(star, boom[0], size=32, bold=True, color=_readable(None, pal[1 % len(pal)]), font=st["font_t"])
        box(s1, 0.7, 1.9, 8.0, 2.7, fill=st["card"], shadow=True)
        text(s1, o["title"], 1.0, 2.0, 7.4, 2.5, size=40, bold=True, color=st["text_card"],
             anchor=MSO_ANCHOR.MIDDLE, font=st["font_t"])
        text(s1, o["subtitle"], 0.8, 4.9, 8.0, 0.9, size=20, color=st["text_bg"])
    elif kind == "blobs":
        box(s1, 8.6, -0.8, 5.2, 5.2, fill=pal[0], line=None, shape=OVAL)
        box(s1, 10.4, 3.2, 3.6, 3.6, fill=pal[1 % len(pal)], line=None, shape=OVAL)
        box(s1, -1.0, 5.3, 3.4, 3.4, fill=pal[2 % len(pal)], line=None, shape=OVAL)
        text(s1, o["title"], 1.0, 2.0, 8.0, 2.2, size=44, bold=True, anchor=MSO_ANCHOR.MIDDLE, font=st["font_t"])
        text(s1, o["subtitle"], 1.0, 4.3, 8.0, 1.0, size=20, color=st["muted"])
    else:
        box(s1, 9.3, 0.9, 3.6, 3.6, fill=None, line=pal[0], shape=OVAL)
        box(s1, 9.8, 1.4, 2.6, 2.6, fill=None, line=pal[1 % len(pal)], shape=OVAL)
        box(s1, 0.6, 2.35, 0.12, 2.3, fill=pal[0], line=None, shape=RECT)
        text(s1, o["title"], 1.0, 2.2, 8.2, 1.9, size=44, bold=True, font=st["font_t"])
        text(s1, o["subtitle"], 1.0, 4.2, 8.2, 1.0, size=20, color=st["muted"])
    text(s1, "Prepared by JARVIS", 1.0, 6.9, 6, 0.4, size=12, color=st["muted"])

    # 2. agenda slide (clickable)
    s2 = new_slide()
    decorate(s2, 0)
    title_text(s2, "Agenda", size=34)
    underline(s2, pal[0])
    agenda_buttons = []
    for i, item in enumerate(content):
        col, row = divmod(i, 4)
        fill = pal[i % len(pal)]
        b = box(s2, 0.8 + col * 6.1, 1.95 + row * 1.15, 5.7, 0.9, fill=fill, shadow=True, radius=0.2)
        label(b, f"{i + 1}   {item['title']}", size=18, color=_readable(None, fill),
              align=PP_ALIGN.LEFT, bold=True)
        agenda_buttons.append(b)
    text(s2, "Click a topic to jump to it (slideshow mode)", 0.8, 6.75, 8, 0.4, size=12, color=st["muted"])

    # 3. content slides
    content_slides = []
    for i, item in enumerate(content):
        s = new_slide()
        content_slides.append(s)
        accent = pal[(i + 1) % len(pal)]
        decorate(s, i + 1)
        title_text(s, item["title"])
        underline(s, accent)
        img = images.get(i)
        card_w = 7.1 if img else 11.8
        box(s, 0.75, 1.8, card_w, 4.75, fill=st["card"], shadow=True)
        tb = s.shapes.add_textbox(Inches(1.05), Inches(2.05), Inches(card_w - 0.6), Inches(4.3))
        tf = tb.text_frame
        tf.word_wrap = True
        size = 22 if sum(len(b) for b in item["bullets"]) < (300 if img else 380) else 19
        mark = accent if _contrast(accent, st["card"]) >= 3 else st["text_card"]
        for j, b in enumerate(item["bullets"]):
            p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
            p.space_after = Pt(14)
            r1 = p.add_run()
            r1.text = "\u25CF  "
            r1.font.size, r1.font.name = Pt(size), st["font_b"]
            r1.font.color.rgb = rgb(mark)
            r2 = p.add_run()
            r2.text = b
            r2.font.size, r2.font.name = Pt(size), st["font_b"]
            r2.font.color.rgb = rgb(st["text_card"])
        if img:
            data, w, h = img
            aw, ah = 4.4, 4.6
            k = min(aw / w, ah / h)
            pw, ph = w * k, h * k
            px, py = 8.15 + (aw - pw) / 2, 1.9 + (ah - ph) / 2
            box(s, px - 0.08, py - 0.08, pw + 0.16, ph + 0.16, fill=accent, shape=RECT, shadow=True)
            s.shapes.add_picture(io.BytesIO(data), Inches(px), Inches(py), Inches(pw), Inches(ph))
        if item["notes"]:
            s.notes_slide.notes_text_frame.text = item["notes"]
        home_button(s, to_agenda, accent)
        text(s, f"{i + 3} / {total}", 11.6, 6.9, 1.2, 0.4, size=12, color=st["muted"], align=PP_ALIGN.RIGHT)

    # 4. key takeaways
    s_take = new_slide()
    decorate(s_take, len(content) + 1)
    title_text(s_take, "Key Takeaways", size=34)
    underline(s_take, pal[0])
    takeaways = o["takeaways"] or [c["bullets"][0] for c in content[:3]]
    for i, t in enumerate(takeaways):
        fill = pal[i % len(pal)]
        b = box(s_take, 0.8, 1.9 + i * 1.2, 11.7, 1.0, fill=fill, shadow=True, radius=0.2)
        label(b, f"{i + 1}   {t}", size=20, color=_readable(None, fill), align=PP_ALIGN.LEFT, bold=True)
    home_button(s_take, to_agenda, pal[0])
    text(s_take, f"{total - 1} / {total}", 11.6, 6.9, 1.2, 0.4, size=12, color=st["muted"], align=PP_ALIGN.RIGHT)

    # 5. closing slide
    s_end = new_slide()
    decorate(s_end, 2)
    if kind == "comic":
        star = box(s_end, 4.6, 0.5, 4.2, 3.6, fill=pal[1 % len(pal)], shape=MSO_SHAPE.EXPLOSION1)
        label(star, "THE END", size=30, bold=True, color=_readable(None, pal[1 % len(pal)]), font=st["font_t"])
    else:
        box(s_end, 4.9, 0.6, 3.5, 3.5, fill=None, line=pal[0], shape=OVAL)
    text(s_end, "Thank You", 0.5, 4.3, 12.3, 1.2, size=48, bold=True, align=PP_ALIGN.CENTER, font=st["font_t"])
    text(s_end, "Questions?", 0.5, 5.4, 12.3, 0.8, size=24, color=st["muted"], align=PP_ALIGN.CENTER)
    if images:
        text(s_end, "Pictures: Pixabay", 9.5, 6.9, 3.3, 0.4, size=11, color=st["muted"], align=PP_ALIGN.RIGHT)
    home_button(s_end, to_agenda, pal[0])

    # make the buttons clickable
    for btn, target in zip(agenda_buttons, content_slides):
        btn.click_action.target_slide = target
    for btn in to_agenda:
        btn.click_action.target_slide = s2

    prs.save(path)
    return total


def make_deck(path, topic, content_count, style_text="", want_images=False):
    """Plan, fetch pictures and build the file. Returns (slide_count, picture_count, style_name)."""
    outline = plan(topic, content_count, style_text, want_images)
    from core import control
    if control.stopped():
        raise RuntimeError("stopped by the user")
    images = {}
    if want_images and images_available():
        images = _fetch_images(outline["slides"], outline["style"]["kind"])
    total = build_deck(path, outline, images)
    return total, len(images), outline["style"]["name"], outline["title"]