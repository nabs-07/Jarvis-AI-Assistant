import os
import sys
import tempfile

# When started without a console (at Windows startup), send messages to a log file instead.
if sys.stdout is None or sys.stderr is None:
    _log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(_log_dir, exist_ok=True)
    _log = open(os.path.join(_log_dir, "jarvis.log"), "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # keep running in the tray when the screen is hidden

    # Only one JARVIS at a time (two would fight over the microphone)
    lock = QLockFile(os.path.join(tempfile.gettempdir(), "jarvis.lock"))
    if not lock.tryLock(100):
        print("JARVIS is already running.")
        return

    window = MainWindow()
    window.start_voice()  # the screen stays hidden until you say "Hey Jarvis"
    sys.exit(app.exec())


if __name__ == "__main__":
    main()