import json
import os
import threading

import psutil
from PySide6.QtCore import QObject, QTimer, QUrl, Qt, Slot
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QVBoxLayout, QWidget

from core import control, hotkey, tts
from core.assistant import VoiceWorker
from core.reminders import ReminderWatcher
from core.weather_watcher import WeatherWatcher
from ui.states import State

HTML_PATH = os.path.join(os.path.dirname(__file__), "web", "index.html")


def _make_icon():
    """Draw a small cyan ring icon for the system tray."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#00e5ff"), 5))
    p.setBrush(QColor("#062033"))
    p.drawEllipse(6, 6, 52, 52)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#00e5ff"))
    p.drawEllipse(24, 24, 16, 16)
    p.end()
    return QIcon(pm)
class _Bridge(QObject):
    """Lets the page (the on-screen microphone button) call into Python."""

    def __init__(self, on_mic):
        super().__init__()
        self._on_mic = on_mic

    @Slot()
    def micClicked(self):
        self._on_mic()

class MainWindow(QWidget):
    """JARVIS lives in the system tray. The fullscreen interface appears when the
    wake word is heard (or a reminder is due) and hides afterwards."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("JARVIS")
        self.setStyleSheet("background-color: #03060c;")
        self._ready = False
        self._voice_requested = False
        self._quitting = False
        self._last_weather = None
        self.worker = None

        self.view = QWebEngineView(self)
        self.view.page().setBackgroundColor(QColor("#03060c"))
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self._bridge = _Bridge(self.on_mic_clicked)
        self._channel = QWebChannel(self)
        self._channel.registerObject("bridge", self._bridge)
        self.view.page().setWebChannel(self._channel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)

        self.view.loadFinished.connect(self._on_loaded)
        self.view.load(QUrl.fromLocalFile(os.path.abspath(HTML_PATH)))

        # Esc hides the screen (JARVIS keeps running in the tray)
        QShortcut(QKeySequence("Esc"), self, activated=self.hide_ui)

        # ---- system tray icon ----
        self.tray = QSystemTrayIcon(_make_icon(), self)
        self.tray.setToolTip("JARVIS - say 'Hey Jarvis'")
        self._menu = QMenu()
        self._menu.addAction("Show JARVIS", self.show_ui)
        self._menu.addAction("Hide JARVIS", self.hide_ui)
        self._menu.addAction("Stop everything now  (Ctrl+Alt+J)", self.emergency_stop)
        self._pause_action = self._menu.addAction("Pause listening", self.toggle_pause)
        self._menu.addSeparator()
        self._menu.addAction("Quit JARVIS", self.quit_app)
        self.tray.setContextMenu(self._menu)
        self.tray.activated.connect(self._on_tray)
        self.tray.show()

        psutil.cpu_percent(None)
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._send_status)
        self._status_timer.start(1000)

        # ---- reminders ----
        self.reminders = ReminderWatcher()
        self.reminders.due.connect(self._on_reminder)
        self.reminders.start()

        # ---- weather panel ----
        self.weather = WeatherWatcher()
        self.weather.updated.connect(self._on_weather)
        self.weather.start()
        
        # ---- global emergency-stop key: Ctrl+Alt+J ----
        hotkey.start()

    # ---- show / hide / quit -------------------------------------------
    def show_ui(self):
        self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def hide_ui(self):
        self.hide()

    def quit_app(self):
        self._quitting = True
        self.reminders.stop()
        self.weather.stop()
        if self.worker is not None:
            self.worker.stop()
            self.worker.wait(4000)
        self.reminders.wait(2000)
        self.weather.wait(2000)
        self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event):
        if self._quitting:
            event.accept()
        else:
            event.ignore()
            self.hide()

    def on_mic_clicked(self):
        if self.worker is not None:
            self.worker.mic_pressed()
    def emergency_stop(self):
        control.request_stop()
        self.add_log("EMERGENCY STOP pressed")

    def toggle_pause(self):
        paused = control.toggle_pause()
        self._pause_action.setText("Resume listening" if paused else "Pause listening")
        self.set_flag("MICROPHONE", "PAUSED" if paused else "LIVE", not paused)
        self.add_log("Listening paused" if paused else "Listening resumed")        

    def _on_tray(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.show_ui()

    # ---- weather ------------------------------------------------------
    def _on_weather(self, data):
        self._last_weather = data
        self._js("setWeather", data)

    # ---- reminders ----------------------------------------------------
    def _on_reminder(self, title):
        self.add_log(f"Reminder: {title}")
        self.tray.showMessage("JARVIS reminder", title, QSystemTrayIcon.Information, 10000)
        if self.worker is not None and self.worker.in_conversation:
            return  # already talking with the user; the notification is enough
        self.show_ui()
        self.set_state(State.RESPONDING)
        self.set_bubble(f"Reminder: {title}")
        threading.Thread(target=self._speak_reminder, args=(title,), daemon=True).start()
        QTimer.singleShot(15000, self._after_reminder)

    def _speak_reminder(self, title):
        tts.speak(f"Excuse me. A reminder: {title}")

    def _after_reminder(self):
        if self.worker is not None and self.worker.in_conversation:
            return
        self.set_state(State.STANDBY)
        self.hide_ui()

    # ---- page loading -----------------------------------------------
    def _on_loaded(self, ok):
        self._ready = ok
        if ok and self._last_weather:
            self._js("setWeather", self._last_weather)
        if ok and self._voice_requested and self.worker is None:
            self._launch_worker()

    def _js(self, fn, *args):
        """Call window.jarvis.<fn>(args) inside the page."""
        if not self._ready:
            return
        arg_text = ", ".join(json.dumps(a) for a in args)
        self.view.page().runJavaScript(f"window.jarvis.{fn}({arg_text})")

    def _send_status(self):
        if self.isVisible():
            self.set_status(psutil.cpu_percent(None), psutil.virtual_memory().percent)

    # ---- voice loop ---------------------------------------------------
    def start_voice(self):
        self._voice_requested = True
        if self._ready and self.worker is None:
            self._launch_worker()

    def _launch_worker(self):
        # Turn off the test keys: from now on the voice loop controls everything
        self.view.page().runJavaScript("window.jarvisLive = true")
        self.worker = VoiceWorker()
        self.worker.state.connect(lambda s: self.set_state(State[s]))
        self.worker.log.connect(self.add_log)
        self.worker.log.connect(lambda m: print("[jarvis]", m, flush=True))
        self.worker.command.connect(self.add_command)
        self.worker.bubble.connect(self.set_bubble)
        self.worker.level.connect(self.set_level)
        self.worker.flag.connect(self.set_flag)
        self.worker.news.connect(lambda topic, items: self._js("setNews", topic, items))
        self.worker.wake.connect(self.show_ui)
        self.worker.sleep.connect(self.hide_ui)
        self.worker.ui_visible.connect(lambda v: self.show_ui() if v else self.hide_ui())
        self.worker.ready.connect(self._announce_ready)
        self.worker.start()

    def _announce_ready(self):
        self.tray.showMessage(
            "JARVIS", "Online. Say \u201CHey Jarvis\u201D to wake me.",
            QSystemTrayIcon.Information, 4000,
        )

    # ---- controls for the page ---------------------------------------
    def set_state(self, state):
        self._js("setState", state.value.lower())

    def add_log(self, text):
        self._js("addLog", text)

    def add_command(self, text):
        self._js("addCommand", text)

    def set_bubble(self, text):
        self._js("setBubble", text)

    def set_level(self, level):
        self._js("setLevel", float(level))

    def set_status(self, cpu, ram):
        self._js("setStatus", float(cpu), float(ram))

    def set_flag(self, name, text, ok):
        self._js("setFlag", name, text, bool(ok))