import ctypes
import os
import time
from contextlib import contextmanager
from datetime import datetime

import psutil

from core import config, confirm, office_tools

set_ui_visible = None   # hook set by the voice worker: hides JARVIS's own screen for screenshots
QUICK = {"set_volume", "media_control", "get_battery"}   # fast actions: no "One moment" filler


# ---------------- volume ----------------
@contextmanager
def _com():
    """Audio control needs Windows COM, which each background thread must switch on."""
    import comtypes
    comtypes.CoInitialize()
    try:
        yield
    finally:
        import gc
        gc.collect()
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass


def _endpoint():
    from pycaw.pycaw import AudioUtilities
    dev = AudioUtilities.GetSpeakers()
    if hasattr(dev, "EndpointVolume"):          # newer pycaw
        return dev.EndpointVolume
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume
    iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def _truthy(v):
    return str(v).strip().lower() in ("true", "1", "yes")


def set_volume(level=None, change=None, mute=None):
    try:
        with _com():
            vol = _endpoint()
            current = round(vol.GetMasterVolumeLevelScalar() * 100)
            target = None
            if level is not None:
                target = int(level)
            elif change is not None:
                target = current + int(change)
            if target is not None:
                target = max(0, min(100, target))
                vol.SetMasterVolumeLevelScalar(target / 100, None)
            if mute is not None:
                vol.SetMute(1 if _truthy(mute) else 0, None)
            now = round(vol.GetMasterVolumeLevelScalar() * 100)   # read it back to verify
            muted = bool(vol.GetMute())
    except Exception as e:
        return f"I could not change the volume: {str(e)[:150]}"
    return f"The volume is now {now} percent" + (" and muted." if muted else ".")


# ---------------- media keys ----------------
_MEDIA = {"play_pause": (0xB3, "play or pause"), "next": (0xB0, "next track"),
          "previous": (0xB1, "previous track")}


_MEDIA_KEYS = {"toggle": 0xB3, "next": 0xB0, "previous": 0xB1}


def _press(vk):
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def _peak_level():
    """Loudest sound the speakers produced just now (0..1), or None if it cannot be measured."""
    try:
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

        with _com():
            dev = AudioUtilities.GetSpeakers()
            raw = getattr(dev, "_dev", dev)
            iface = raw.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
            meter = cast(iface, POINTER(IAudioMeterInformation))
            peak = 0.0
            for _ in range(12):                      # listen for about 0.6 seconds
                peak = max(peak, float(meter.GetPeakValue()))
                time.sleep(0.05)
            return peak
    except Exception:
        return None


def _is_playing():
    peak = _peak_level()
    return None if peak is None else peak > 0.005


def media_control(action="pause"):
    action = str(action).lower().strip()
    if action in ("play_pause", "toggle"):
        action = "toggle"
    if action in ("next", "previous"):
        try:
            _press(_MEDIA_KEYS[action])
        except Exception as e:
            return f"I could not send the media key: {e}"
        return f"Sent the {action} track key. I cannot confirm which song is playing now."
    if action not in ("pause", "play", "toggle"):
        return "I only know pause, play, next and previous."

    playing = _is_playing()
    if action == "toggle" or playing is None:        # no meter available: blind key press
        try:
            _press(_MEDIA_KEYS["toggle"])
        except Exception as e:
            return f"I could not send the media key: {e}"
        return "Sent the play or pause key. I cannot measure the sound on this laptop, so I cannot confirm the result."

    if action == "pause":
        if not playing:
            return "Nothing seems to be playing right now, so I did nothing."
        _press(_MEDIA_KEYS["toggle"])
        time.sleep(1.0)
        if _is_playing():
            return "I sent the pause key, but sound is still coming out, so it may not have paused."
        return "Paused. The sound has stopped."

    if playing:                                       # action == "play"
        return "Sound is already playing, so I did nothing."
    _press(_MEDIA_KEYS["toggle"])
    time.sleep(1.5)
    if _is_playing():
        return "Resumed. Sound is playing again."
    return "I sent the play key, but I do not hear any sound yet."


# ---------------- battery ----------------
def get_battery():
    b = psutil.sensors_battery()
    if b is None:
        return "This computer reports no battery."
    state = "charging" if b.power_plugged else "not charging"
    return f"The battery is at {round(b.percent)} percent and {state}."


# ---------------- screenshot ----------------
def take_screenshot():
    try:
        from PIL import Image, ImageGrab
    except ImportError:
        return "The Pillow library is not installed, so I cannot take screenshots yet."
    folder = os.path.join(config.OUTPUT_DIR, "Screenshots")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"Screenshot {datetime.now():%Y-%m-%d %H-%M-%S}.png")
    try:
        if set_ui_visible:
            set_ui_visible(False)     # hide JARVIS's own screen so it is not in the picture
            time.sleep(1.2)
        try:
            ImageGrab.grab(all_screens=True).save(path)
        finally:
            if set_ui_visible:
                set_ui_visible(True)
        if os.path.getsize(path) == 0:
            return "The screenshot file came out empty, so it failed."
        width, height = Image.open(path).size
    except Exception as e:
        return f"I could not take the screenshot: {str(e)[:150]}"
    office_tools._register(path, "screenshot")
    return (f"Saved a screenshot ({width} by {height}) as {os.path.basename(path)} in the "
            "Screenshots folder inside the JARVIS folder in Downloads.")


# ---------------- lock (needs a yes) ----------------
def lock_screen():
    def action():
        return "Locked." if ctypes.windll.user32.LockWorkStation() else "Windows did not lock the screen."

    confirm.request("lock your laptop; you will need your password to unlock it", action)
    return "Nothing has been locked yet. The system will now ask the user to confirm."


SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "set_volume",
            "description": (
                "Change or read the laptop's speaker volume. Give 'level' (0-100) for an exact value, "
                "'change' (for example 10 or -10) to go up or down, or 'mute' true/false. "
                "Give nothing to just read the volume."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "level": {"type": "integer"},
                    "change": {"type": "integer"},
                    "mute": {"type": "boolean"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "media_control",
                        "description": (
                "Pause or resume the music or video that is playing, or skip to the next or "
                "previous track. Use 'pause' for pause or stop, and 'play' for play or resume."
            ),
            "parameters": {
                "type": "object",
                "properties": {"action": {"type": "string", "enum": ["pause", "play", "next", "previous"]}},
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_screenshot",
            "description": "Take a screenshot of the whole desktop and save it in the JARVIS folder in Downloads.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_battery",
            "description": "Read the laptop's battery level and charging state.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lock_screen",
            "description": "Lock the laptop. This only PREPARES the action; the user must then say yes.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

FUNCS = {
    "set_volume": set_volume,
    "media_control": media_control,
    "take_screenshot": take_screenshot,
    "get_battery": get_battery,
    "lock_screen": lock_screen,
}


if __name__ == "__main__":
    print(get_battery())
    print(set_volume())
    print(set_volume(level=25))
    print(set_volume(change=15))
    print(take_screenshot())