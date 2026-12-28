import time

from PySide6.QtCore import QThread, Signal

from core import store


class ReminderWatcher(QThread):
    """Checks the task list every ~10 seconds and announces tasks that have come due."""

    due = Signal(str)

    def __init__(self):
        super().__init__()
        self._abort = False

    def stop(self):
        self._abort = True

    def run(self):
        while not self._abort:
            try:
                for title in store.pop_due_reminders():
                    self.due.emit(title)
            except Exception as e:
                print(f"[reminders] {e}", flush=True)
            for _ in range(20):          # 20 x 0.5 s, but stay quick to stop
                if self._abort:
                    return
                time.sleep(0.5)