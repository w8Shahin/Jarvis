"""
WeatherWidget — renders a :class:`WeatherSnapshot` as a HUD card.

Draws a hand-painted weather glyph (sun, cloud, rain, snow, storm, fog) chosen
by the snapshot's icon key, plus temperature, label, humidity and wind. All
glyphs are vector-painted so they scale crisply at any DPI and recolour with
the active theme.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

from ...api.weather import WeatherSnapshot
from .base import HudWidget


class WeatherWidget(HudWidget):
    """A self-contained weather display card."""

    def __init__(self, parent=None, *, theme=None) -> None:
        super().__init__(parent, theme=theme)
        self._snapshot: WeatherSnapshot | None = None
        self._placeholder = "—"
        self.setMinimumSize(180, 120)

    def set_snapshot(self, snap: WeatherSnapshot | None) -> None:
        self._snapshot = snap
        self.update()

    def paintEvent(self, _event) -> None:
        painter = self._painter()
        try:
            w, h = self.width(), self.height()
            primary = QColor(self._theme.primary) if self._theme else QColor("#22d3ee")
            accent = QColor(self._theme.accent) if self._theme else QColor("#67e8f9")
            text = QColor(self._theme.text) if self._theme else QColor("#e5e7eb")
            muted = QColor(self._theme.text_muted) if self._theme else QColor("#64748b")
            warning = QColor(self._theme.warning) if self._theme else QColor("#fbbf24")

            snap = self._snapshot
            # Icon on the left.
            icon_cx, icon_cy = 38, h / 2.0
            icon_color = warning if snap and snap.is_day else primary
            icon_key = snap.icon if snap else "unknown"
            self._draw_icon(painter, icon_key, icon_cx, icon_cy, 22, icon_color, accent, muted)

            # Temperature + label on the right.
            x0 = 78
            painter.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
            painter.setPen(text)
            if snap:
                temp_str = f"{snap.temperature_c:.0f}°"
            else:
                temp_str = self._placeholder
            painter.drawText(QRectF(x0, 8, w - x0, 34), Qt.AlignmentFlag.AlignLeft, temp_str)

            painter.setFont(QFont("Segoe UI", 9))
            painter.setPen(muted)
            label = snap.label if snap else "No data"
            painter.drawText(QRectF(x0, 40, w - x0, 16), Qt.AlignmentFlag.AlignLeft, label)
            if snap:
                city = snap.city[:22]
                painter.drawText(QRectF(x0, 56, w - x0, 16),
                                 Qt.AlignmentFlag.AlignLeft, city)

            # Detail row: humidity + wind.
            if snap:
                detail = f"Humidity {snap.humidity:.0f}%   ·   Wind {snap.wind_kmh:.0f} km/h"
                painter.setFont(QFont("Segoe UI", 8))
                painter.setPen(accent)
                painter.drawText(QRectF(x0, 74, w - x0 - 8, 16),
                                 Qt.AlignmentFlag.AlignLeft, detail)
        finally:
            painter.end()

    # ------------------------------------------------------------------
    # Vector glyphs
    # ------------------------------------------------------------------

    def _draw_icon(self, p, key: str, cx: float, cy: float, r: float,
                   primary: QColor, accent: QColor, muted: QColor) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Common cloud helper.
        def cloud(ox: float, oy: float, scale: float, color: QColor):
            path = QPainterPath()
            path.addEllipse(QRectF(ox - 8 * scale, oy - 4 * scale, 16 * scale, 12 * scale))
            path.addEllipse(QRectF(ox + 2 * scale, oy - 6 * scale, 14 * scale, 14 * scale))
            path.addEllipse(QRectF(ox - 12 * scale, oy + 2 * scale, 14 * scale, 10 * scale))
            p.setBrush(color)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(path)

        if key in ("sun",):
            self._sun(p, cx, cy, r, primary)
        elif key == "cloud-sun":
            self._sun(p, cx - 6, cy - 6, r * 0.7, primary)
            cloud(cx + 4, cy + 4, 1.0, muted)
        elif key in ("cloud", "fog"):
            cloud(cx, cy, 1.2, muted)
            if key == "fog":
                p.setPen(QPen(muted, 1.4))
                for i in range(3):
                    y = cy + 6 + i * 4
                    p.drawLine(int(cx - 14), int(y), int(cx + 14), int(y))
        elif key == "rain":
            cloud(cx, cy - 4, 1.2, muted)
            p.setPen(QPen(accent, 2, Qt.PenStyle.RoundCap))
            for i, dx in enumerate((-8, 0, 8)):
                p.drawLine(int(cx + dx), int(cy + 6), int(cx + dx - 2), int(cy + 14))
        elif key == "drizzle":
            cloud(cx, cy - 4, 1.0, muted)
            p.setPen(QPen(accent, 1.4, Qt.PenStyle.RoundCap))
            for dx in (-6, 0, 6):
                p.drawLine(int(cx + dx), int(cy + 6), int(cx + dx - 1), int(cy + 11))
        elif key == "snow":
            cloud(cx, cy - 4, 1.2, muted)
            p.setBrush(accent)
            p.setPen(Qt.PenStyle.NoPen)
            for dx in (-8, 0, 8):
                p.drawEllipse(QRectF(cx + dx - 1.5, cy + 8, 3, 3))
        elif key == "storm":
            cloud(cx, cy - 4, 1.2, QColor("#94a3b8"))
            # Lightning bolt.
            bolt = QPainterPath(QPointF(cx + 2, cy + 4))
            bolt.lineTo(cx - 4, cy + 12)
            bolt.lineTo(cx, cy + 12)
            bolt.lineTo(cx - 2, cy + 20)
            bolt.lineTo(cx + 6, cy + 9)
            bolt.lineTo(cx + 1, cy + 9)
            bolt.closeSubpath()
            p.setBrush(QColor("#fbbf24"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(bolt)
        else:
            # Unknown: dashed circle.
            pen = QPen(muted, 1.5, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))

    def _sun(self, p, cx, cy, r, color) -> None:
        # Glow.
        p.setBrush(self._glow(color, cx, cy, r * 1.8, alpha=80))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(cx - r * 1.8, cy - r * 1.8, r * 3.6, r * 3.6))
        # Rays.
        p.setPen(QPen(color, 2, Qt.PenStyle.RoundCap))
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(int(cx + math.cos(a) * r * 1.25), int(cy + math.sin(a) * r * 1.25),
                       int(cx + math.cos(a) * r * 1.55), int(cy + math.sin(a) * r * 1.55))
        # Disc.
        p.setBrush(color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))


__all__ = ["WeatherWidget"]
