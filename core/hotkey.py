import ctypes
import threading
from ctypes import wintypes

from core import control

MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
VK_J = 0x4A
WM_HOTKEY = 0x0312
_HOTKEY_ID = 1


def _loop():
    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(None, _HOTKEY_ID, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_J):
        print("[hotkey] Could not register Ctrl+Alt+J (another program may be using it).", flush=True)
        return
    msg = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                print("[hotkey] STOP pressed", flush=True)
                control.request_stop()
    finally:
        user32.UnregisterHotKey(None, _HOTKEY_ID)


def start():
    """Start listening for the global emergency-stop key (Ctrl+Alt+J) in the background."""
    threading.Thread(target=_loop, daemon=True).start()