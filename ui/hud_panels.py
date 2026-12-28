import time

import psutil
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

ACCENT = QColor("#00e5ff")
OK_COLOR = QColor("#4dffb0")
BAD_COLOR = QColor("#ff5c5c")
TEXT_COLOR = QColor("#cfeff5")


def _a(color, a):
    c = QColor(color)
    c.setAlpha(max(0, min(255, int(a))))
    return c


class BasePanel(QWidget):
    """A translucent HUD panel with a title. Subclasses draw their content."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self._title = title
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def draw_frame(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        rect = QRectF(1, 1, w - 2, self.height() - 2)
        p.setPen(QPen(_a(ACCENT, 70), 1))
        p.setBrush(_a(QColor("#08141e"), 170))
        p.drawRoundedRect(rect, 8, 8)

        f = QFont("Segoe UI", 9)
        f.setBold(True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 3)
        p.setFont(f)
        p.setPen(_a(ACCENT, 200))
        p.drawText(
            QRectF(14, 8, w - 28, 20),
            Qt.AlignLeft | Qt.AlignVCenter,
            self._title,
        )
        p.setPen(QPen(_a(ACCENT, 50), 1))
        p.drawLine(14, 32, w - 14, 32)


class StatusPanel(BasePanel):
    """CPU / memory bars plus on/off indicators for mic, wake word, AI link."""

    def __init__(self, parent=None):
        super().__init__("SYSTEM STATUS", parent)
        self.cpu = 0.0
        self.ram = 0.0
        # name -> (text, ok?)
        self.flags = {
            "MICROPHONE": ("OFF", False),
            "WAKE WORD": ("OFF", False),
            "AI LINK": ("OFFLINE", False),
        }
        psutil.cpu_percent(None)  # first call primes the counter
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(1000)

    def set_flag(self, name, text, ok):
        self.flags[name] = (text, ok)
        self.update()

    def _refresh(self):
        self.cpu = psutil.cpu_percent(None)
        self.ram = psutil.virtual_memory().percent
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        self.draw_frame(p)
        w = self.width()
        font = QFont("Consolas", 10)
        p.setFont(font)

        y = 44
        for label, value in (("CPU", self.cpu), ("MEMORY", self.ram)):
            p.setPen(_a(TEXT_COLOR, 200))
            p.drawText(QRectF(14, y, w - 28, 18), Qt.AlignLeft, label)
            p.drawText(QRectF(14, y, w - 28, 18), Qt.AlignRight, f"{value:.0f}%")
            # bar
            p.setPen(Qt.NoPen)
            p.setBrush(_a(ACCENT, 35))
            p.drawRoundedRect(QRectF(14, y + 22, w - 28, 6), 3, 3)
            p.setBrush(_a(ACCENT, 200))
            p.drawRoundedRect(QRectF(14, y + 22, (w - 28) * value / 100, 6), 3, 3)
            y += 42

        for name, (text, ok) in self.flags.items():
            p.setPen(_a(TEXT_COLOR, 200))
            p.drawText(QRectF(14, y, w - 28, 18), Qt.AlignLeft, name)
            p.setPen(OK_COLOR if ok else BAD_COLOR)
            p.drawText(QRectF(14, y, w - 28, 18), Qt.AlignRight, text)
            y += 26


class ListPanel(BasePanel):
    """Scrolling list of lines, newest at the bottom, older ones fade."""

    LINE_H = 22

    def __init__(self, title, show_time=True, parent=None):
        super().__init__(title, parent)
        self._show_time = show_time
        self._items = []  # (timestamp, text)

    def add(self, text):
        self._items.append((time.strftime("%H:%M:%S"), text))
        self._items = self._items[-50:]
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        self.draw_frame(p)
        font = QFont("Consolas", 10)
        p.setFont(font)
        fm = QFontMetrics(font)

        capacity = max(1, (self.height() - 46) // self.LINE_H)
        visible = self._items[-capacity:]
        n = len(visible)
        y = 40
        for i, (ts, text) in enumerate(visible):
            age = n - 1 - i  # 0 = newest
            alpha = max(90, 255 - age * 20)
            x = 14
            if self._show_time:
                p.setPen(_a(ACCENT, alpha * 0.55))
                p.drawText(x, y + self.LINE_H - 6, ts)
                x += fm.horizontalAdvance(ts) + 10
            avail = self.width() - x - 12
            shown = fm.elidedText(text, Qt.ElideRight, avail)
            p.setPen(_a(TEXT_COLOR, alpha))
            p.drawText(x, y + self.LINE_H - 6, shown)
            y += self.LINE_H