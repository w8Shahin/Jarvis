"""
Clock and Calendar widgets.

* :class:`ClockWidget` — a custom-painted analogue + digital clock with a
  second hand that sweeps smoothly. Updates via an internal timer.
* :class:`CalendarWidget` — a compact month grid highlighting today, with
  theme-aware styling and forward/back navigation.

Both are pure-presentation components: they read the system clock and never
talk to the network.
"""

from __future__ import annotations

import calendar
import math
from datetime import date, datetime

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPen

from .base import HudWidget


class ClockWidget(HudWidget):
    """Analogue dial with a digital readout below it."""

    def __init__(self, parent=None, *, theme=None, twenty_four: bool = True) -> None:
        super().__init__(parent, theme=theme)
        self._twenty_four = twenty_four
        self.add_target(lambda _t: None)  # keep animation timer running
        # Smooth second hand: repaint ~every 50ms.
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self._timer.start(50)
        self.setMinimumSize(150, 150)

    def paintEvent(self, _event) -> None:
        painter = self._painter()
        try:
            w, h = self.width(), self.height()
            cx, cy = w / 2.0, h * 0.42
            radius = min(w, h * 0.84) / 2.0 - 8
            if radius <= 0:
                return
            primary = QColor(self._theme.primary) if self._theme else QColor("#22d3ee")
            accent = QColor(self._theme.accent) if self._theme else QColor("#67e8f9")
            text = QColor(self._theme.text) if self._theme else QColor("#e5e7eb")
            muted = QColor(self._theme.text_muted) if self._theme else QColor("#64748b")

            # Subtle glow.
            painter.setBrush(self._glow(primary, cx, cy, radius + 10, alpha=30))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(cx - radius - 10, cy - radius - 10,
                                       (radius + 10) * 2, (radius + 10) * 2))

            # Face ring.
            ring = QPen(muted)
            ring.setWidthF(1.5)
            painter.setPen(ring)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))

            # Hour ticks.
            for i in range(12):
                angle = math.radians(90 - i * 30)
                r1 = radius - 4
                r2 = radius - (12 if i % 3 == 0 else 7)
                pen = QPen(accent if i % 3 == 0 else muted)
                pen.setWidthF(2.0 if i % 3 == 0 else 1.0)
                painter.setPen(pen)
                painter.drawLine(
                    int(cx + math.cos(angle) * r1), int(cy - math.sin(angle) * r1),
                    int(cx + math.cos(angle) * r2), int(cy - math.sin(angle) * r2),
                )

            now = datetime.now()
            sec = now.second + now.microsecond / 1_000_000
            minute = now.minute + sec / 60
            hour = (now.hour % 12) + minute / 60

            # Hands.
            self._draw_hand(painter, cx, cy, hour * 30, radius * 0.5, text, 3.5)
            self._draw_hand(painter, cx, cy, minute * 6, radius * 0.75, accent, 2.5)
            self._draw_hand(painter, cx, cy, sec * 6, radius * 0.85, primary, 1.2)

            # Centre cap.
            painter.setBrush(primary)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(cx - 3, cy - 3, 6, 6))

            # Digital readout.
            time_str = now.strftime("%H:%M:%S" if self._twenty_four else "%I:%M:%S %p")
            date_str = now.strftime("%a, %d %b %Y")
            painter.setFont(QFont("Segoe UI", int(max(11, radius / 5)), QFont.Weight.Bold))
            painter.setPen(text)
            painter.drawText(QRectF(0, h * 0.80, w, 22), Qt.AlignmentFlag.AlignCenter, time_str)
            painter.setFont(QFont("Segoe UI", 8))
            painter.setPen(muted)
            painter.drawText(QRectF(0, h * 0.80 + 20, w, 16), Qt.AlignmentFlag.AlignCenter, date_str)
        finally:
            painter.end()

    def _draw_hand(self, painter, cx, cy, angle_deg, length, color, width) -> None:
        # Qt y is downward; convert to standard math angle.
        angle = math.radians(90 - angle_deg)
        pen = QPen(color)
        pen.setWidthF(width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(int(cx), int(cy),
                         int(cx + math.cos(angle) * length),
                         int(cy - math.sin(angle) * length))


class CalendarWidget(HudWidget):
    """A compact, theme-aware month calendar."""

    def __init__(self, parent=None, *, theme=None) -> None:
        super().__init__(parent, theme=theme)
        self._view = date.today().replace(day=1)
        self._today = date.today()
        self.setMinimumHeight(170)

    def navigate(self, delta_months: int) -> None:
        month = self._view.month - 1 + delta_months
        year = self._view.year + month // 12
        month = month % 12 + 1
        self._view = self._view.replace(year=year, month=month)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = self._painter()
        try:
            w, h = self.width(), self.height()
            text = QColor(self._theme.text) if self._theme else QColor("#e5e7eb")
            muted = QColor(self._theme.text_muted) if self._theme else QColor("#64748b")
            primary = QColor(self._theme.primary) if self._theme else QColor("#22d3ee")
            accent = QColor(self._theme.accent) if self._theme else QColor("#67e8f9")

            # Header.
            title = self._view.strftime("%B %Y")
            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            painter.setPen(text)
            painter.drawText(QRectF(0, 0, w, 22), Qt.AlignmentFlag.AlignCenter, title)

            # Weekday row.
            days = ["M", "T", "W", "T", "F", "S", "S"]
            top = 26
            cell_w = w / 7.0
            grid_top = top + 18
            row_h = (h - grid_top) / 6.0
            painter.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            painter.setPen(muted)
            for i, d in enumerate(days):
                painter.drawText(QRectF(i * cell_w, top, cell_w, 16),
                                 Qt.AlignmentFlag.AlignCenter, d)

            # Day cells.
            cal = calendar.Calendar(firstweekday=0)
            weeks = cal.monthdatescalendar(self._view.year, self._view.month)
            painter.setFont(QFont("Segoe UI", 8))
            for wi, week in enumerate(weeks):
                for di, day in enumerate(week):
                    x = di * cell_w
                    y = grid_top + wi * row_h
                    in_month = day.month == self._view.month
                    is_today = day == self._today
                    if is_today:
                        # Highlight circle.
                        painter.setBrush(primary)
                        painter.setPen(Qt.PenStyle.NoPen)
                        cx = x + cell_w / 2
                        cy = y + row_h / 2
                        r = min(cell_w, row_h) * 0.42
                        painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
                        painter.setPen(QColor(self._theme.text_on_accent)
                                       if self._theme else QColor("#061018"))
                    elif in_month:
                        painter.setPen(text)
                    else:
                        painter.setPen(muted)
                    painter.drawText(QRectF(x, y, cell_w, row_h),
                                     Qt.AlignmentFlag.AlignCenter, str(day.day))
        finally:
            painter.end()


__all__ = ["ClockWidget", "CalendarWidget"]
