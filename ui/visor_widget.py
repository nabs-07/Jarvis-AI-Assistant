import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from ui.states import PULSE_SPEED, RING_SPEED, STATE_COLORS, State

FRAME_MS = 33  # about 30 frames per second, easy on a modest CPU


def _alpha(color, a):
    c = QColor(color)
    c.setAlpha(max(0, min(255, int(a))))
    return c


def _lerp_color(a, b, k):
    return QColor(
        int(a.red() + (b.red() - a.red()) * k),
        int(a.green() + (b.green() - a.green()) * k),
        int(a.blue() + (b.blue() - a.blue()) * k),
    )


class VisorWidget(QWidget):
    """The animated central entity. Draws itself based on the current state."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = State.STANDBY
        self._t = 0.0
        self._openness = 0.0  # 0 = eyes closed (standby), 1 = fully open
        self._color = QColor(STATE_COLORS[State.STANDBY])

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(FRAME_MS)

    # ---- public API -------------------------------------------------
    def set_state(self, state):
        self._state = state

    def state(self):
        return self._state

    # ---- animation --------------------------------------------------
    def _tick(self):
        self._t += FRAME_MS / 1000.0
        target_open = 0.08 if self._state == State.STANDBY else 1.0
        self._openness += (target_open - self._openness) * 0.12
        target_color = QColor(STATE_COLORS[self._state])
        self._color = _lerp_color(self._color, target_color, 0.10)
        self.update()

    # ---- drawing ----------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        s = min(w, h)
        cx, cy = w / 2, h * 0.46
        o = self._openness
        col = self._color
        state = self._state
        pulse = 0.5 + 0.5 * math.sin(self._t * PULSE_SPEED[state])

        # Background
        p.fillRect(self.rect(), QColor("#05080d"))

        # Soft ambient glow
        g = QRadialGradient(QPointF(cx, cy), s * 0.62)
        g.setColorAt(0, _alpha(col, 40 + 40 * o * pulse))
        g.setColorAt(1, _alpha(col, 0))
        p.fillRect(self.rect(), QBrush(g))

        # Rotating arc rings
        ring_speed = RING_SPEED[state]
        for i, (rad, span) in enumerate(((0.34, 70), (0.39, 110), (0.44, 40))):
            r = s * rad
            p.setPen(QPen(_alpha(col, 70 + 80 * o), 2 if i == 0 else 1))
            p.setBrush(Qt.NoBrush)
            direction = 1 if i % 2 == 0 else -1
            start = (self._t * ring_speed * direction * (1 + i * 0.5)) % 360
            for k in range(3):
                p.drawArc(
                    QRectF(cx - r, cy - r, 2 * r, 2 * r),
                    int((start + k * 120) * 16),
                    int(span * 16),
                )

        # Visor body
        vw, vh = s * 0.52, s * 0.26
        visor = QPainterPath()
        visor.addRoundedRect(
            QRectF(cx - vw / 2, cy - vh / 2, vw, vh), s * 0.09, s * 0.09
        )
        lg = QLinearGradient(cx, cy - vh / 2, cx, cy + vh / 2)
        lg.setColorAt(0, QColor("#101c2a"))
        lg.setColorAt(1, QColor("#070c13"))
        p.setBrush(QBrush(lg))
        p.setPen(QPen(_alpha(col, 90 + 100 * o), 2))
        p.drawPath(visor)

        # Scanning sweep across the visor while thinking / executing
        if state in (State.THINKING, State.EXECUTING):
            p.save()
            p.setClipPath(visor)
            sweep_x = cx - vw / 2 + ((self._t * 0.6) % 1.0) * vw
            sg = QLinearGradient(sweep_x - 40, 0, sweep_x + 40, 0)
            sg.setColorAt(0, _alpha(col, 0))
            sg.setColorAt(0.5, _alpha(col, 90))
            sg.setColorAt(1, _alpha(col, 0))
            p.fillRect(QRectF(sweep_x - 40, cy - vh / 2, 80, vh), QBrush(sg))
            p.restore()

        # Eyes
        eye_w = s * 0.13
        eye_h = max(3.0, s * 0.05 * o)
        for sign in (-1, 1):
            ex = cx + sign * s * 0.115
            ey = cy - vh * 0.04
            eg = QRadialGradient(QPointF(ex, ey), eye_w * 1.1)
            eg.setColorAt(0, _alpha(col, 150 * o + 20))
            eg.setColorAt(1, _alpha(col, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(eg))
            p.drawEllipse(QPointF(ex, ey), eye_w * 1.1, eye_w * 0.7)

            bright = _lerp_color(col, QColor("#ffffff"), 0.35 * o)
            p.setBrush(_alpha(bright, 170 + 85 * pulse * o))
            p.drawRoundedRect(
                QRectF(ex - eye_w / 2, ey - eye_h / 2, eye_w, eye_h),
                eye_h / 2,
                eye_h / 2,
            )

        # Energy core below the visor
        core_y = cy + vh / 2 + s * 0.07
        cr = s * 0.03 * (1 + 0.25 * pulse * (0.3 + 0.7 * o))
        cg = QRadialGradient(QPointF(cx, core_y), cr * 3)
        cg.setColorAt(0, _lerp_color(col, QColor("#ffffff"), 0.6))
        cg.setColorAt(0.35, _alpha(col, 220))
        cg.setColorAt(1, _alpha(col, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(cg))
        p.drawEllipse(QPointF(cx, core_y), cr * 3, cr * 3)
        p.setPen(QPen(_alpha(col, 120), 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, core_y), cr * 1.8, cr * 1.8)

        # Listening: ripples spreading out from the core
        if state == State.LISTENING:
            for k in range(2):
                ph = ((self._t * 0.5) + k * 0.5) % 1.0
                rr = s * 0.06 + ph * s * 0.26
                p.setPen(QPen(_alpha(col, 140 * (1 - ph)), 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(cx, core_y), rr, rr)

        # Responding: small waveform bars
        if state == State.RESPONDING:
            n = 21
            gap = s * 0.016
            base_y = core_y + s * 0.11
            p.setPen(Qt.NoPen)
            p.setBrush(_alpha(col, 200))
            for i in range(n):
                hgt = s * 0.01 + s * 0.04 * abs(
                    math.sin(self._t * 5 + i * 0.6)
                ) * (0.5 + 0.5 * math.sin(i * 0.3 + 1))
                bx = cx + (i - (n - 1) / 2) * gap
                p.drawRoundedRect(
                    QRectF(bx - s * 0.003, base_y - hgt / 2, s * 0.006, hgt),
                    s * 0.003,
                    s * 0.003,
                )

        # Title at top
        title_font = QFont("Segoe UI", 12)
        title_font.setLetterSpacing(QFont.AbsoluteSpacing, 8)
        p.setFont(title_font)
        p.setPen(_alpha(col, 160))
        p.drawText(QRectF(0, h * 0.04, w, 30), Qt.AlignCenter, "J.A.R.V.I.S")

        # State label
        label_font = QFont("Segoe UI", max(12, int(s * 0.022)))
        label_font.setLetterSpacing(QFont.AbsoluteSpacing, 6)
        p.setFont(label_font)
        p.setPen(_alpha(col, 230))
        p.drawText(QRectF(0, h * 0.80, w, 40), Qt.AlignCenter, state.value)

        # Key hint
        hint_font = QFont("Segoe UI", 10)
        hint_font.setLetterSpacing(QFont.AbsoluteSpacing, 2)
        p.setFont(hint_font)
        p.setPen(_alpha(col, 90))
        p.drawText(
            QRectF(0, h - 50, w, 30),
            Qt.AlignCenter,
            "1 STANDBY   2 LISTENING   3 THINKING   4 EXECUTING   5 RESPONDING   SPACE WAKE/SLEEP   ESC EXIT",
        )