import time

from PySide6.QtCore import QThread, Signal

from core import weather


class WeatherWatcher(QThread):
    """Fetches the weather for the on-screen panel now, then every 20 minutes."""

    updated = Signal(dict)

    def __init__(self):
        super().__init__()
        self._abort = False

    def stop(self):
        self._abort = True

    def run(self):
        while not self._abort:
            wait = 20 * 60
            try:
                self.updated.emit(weather.panel_data())
            except Exception as e:
                print(f"[weather] {e}", flush=True)
                wait = 60  # try again sooner if it failed
            for _ in range(wait):
                if self._abort:
                    return
                time.sleep(1)