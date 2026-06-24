"""
CircularGauge — the signature NEXUS HUD element.

A glowing arc gauge with:
* an outer tick-mark ring (24 segments),
* a coloured progress arc (0..max),
* an animated sweep that eases toward the target value,
* a central readout (big value + small label),
* colour shifts as the value crosses warning / danger thresholds.

Used for CPU, RAM, GPU, Disk and the headline System Health gauge.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPen

from .base import HudWidget


@dataclass
class GaugeColoring:
    """Threshold-driven colour palette for a gauge."""
    low: QColor        # 0..50%
    mid: QColor        # 50..80%
    high: QColor       # 80..100%

    @classmethod
    def for_metric(cls, low="#34d399", mid="#fbbf24", high="#f87171") -> "GaugeColoring":
        return cls(QColor(low), QColor(mid), QColor(high))


def _ease_out_cubic(t: float) -> float:
    """Perceptually smooth ease-out. t in [0,1]."""
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


class CircularGauge(HudWidget):
    """Animated circular percentage gauge.

    Parameters
    ----------
    title:
        Small uppercase label under the value.
    unit:
        Suffix drawn next to the value (e.g. "%", "°C").
    maximum:
        Value representing 100% of the arc.
    decimals:
        Number of decimal places shown in the readout.
    """

    def __init__(
        self,
        title: str = "CPU",
        unit: str = "%",
        maximum: float = 100.0,
        decimals: int = 0,
        parent=None,
        *,
        theme=None,
    ) -> None:
        super().__init__(parent, theme=theme)
        self._title = title
        self._unit = unit
        self._maximum = maximum
        self._decimals = decimals
        self._target: float = 0.0          # value we're animating toward
        self._displayed: float = 0.0       # currently shown value (eased)
        self._coloring = GaugeColoring.for_metric()
        self._subtitle: str = ""           # optional secondary line
        # Per-frame ease toward target.
        self.add_target(self._ease_step)
        self.setMinimumSize(150, 150)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_value(self, value: float, subtitle: str = "") -> None:
        """Set the target value. The displayed value eases toward it."""
        self._target = max(0.0, min(value, self._maximum))
        self._subtitle = subtitle

    def set_coloring(self, coloring: GaugeColoring) -> None:
        self._coloring = coloring
        self.update()

    def set_title(self, title: str) -> None:
        self._title = title
        self.update()

    @property
    def fraction(self) -> float:
        """Current fraction (0..1) of the arc that is filled."""
        return max(0.0, min(self._displayed / self._maximum, 1.0)) if self._maximum else 0.0

    # ------------------------------------------------------------------
    # Animation step
    # ------------------------------------------------------------------

    def _ease_step(self, _dt: float) -> None:
        # Move ~25% of the remaining distance each frame at 30fps => smooth
        # but responsive. Scale by frame-rate independence factor.
        remaining = self._target - self._displayed
        if abs(remaining) < 0.05:
            self._displayed = self._target
            return
        # dt is elapsed seconds; compute a frame-rate-independent lerp factor.
        # We use a fixed time constant so speed doesn't depend on fps.
        factor = 1 - math.exp(-8.0 * (1.0 / max(self._fps, 1)))
        self._displayed += remaining * factor

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def _color_for_fraction(self, frac: float) -> QColor:
        c = self._coloring
        if frac < 0.5:
            return c.low
        if frac < 0.8:
            # blend low->mid
            t = _ease_out_cubic((frac - 0.5) / 0.3)
            return _blend(c.low, c.mid, t)
        t = _ease_out_cubic((frac - 0.8) / 0.2)
        return _blend(c.mid, c.high, t)

    def paintEvent(self, _event) -> None:  # noqa: D401 - Qt override
        painter = self._painter()
        try:
            w, h = self.width(), self.height()
            cx, cy = w / 2.0, h / 2.0
            # Leave room for the glow + ticks.
            margin = 18
            radius = min(w, h) / 2.0 - margin
            if radius <= 0:
                return

            frac = self.fraction
            primary = QColor(self._theme.primary) if self._theme else QColor("#22d3ee")
            value_color = self._color_for_fraction(frac)
            muted = QColor(self._theme.text_muted) if self._theme else QColor("#64748b")

            # Soft outer glow halo.
            glow_radius = radius + margin
            painter.setBrush(self._glow(primary, cx, cy, glow_radius, alpha=38))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(cx - glow_radius, cy - glow_radius,
                                       glow_radius * 2, glow_radius * 2))

            # --- Background track ---
            track_pen = QPen(QColor(muted))
            track_pen.setWidthF(8)
            track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(track_pen)
            start_angle = 225 * 16          # Qt angles are in 1/16ths of a degree
            span_angle = 270 * 16           # 270° arc, leaving a 90° gap at the bottom
            painter.drawArc(self._arc_rect(cx, cy, radius), start_angle, span_angle)

            # --- Tick marks (24 segments around the track) ---
            self._draw_ticks(painter, cx, cy, radius, muted)

            # --- Value arc ---
            value_pen = QPen(value_color)
            value_pen.setWidthF(10)
            value_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(value_pen)
            value_span = int(-span_angle * frac)
            painter.drawArc(self._arc_rect(cx, cy, radius), start_angle, value_span)

            # --- Centre readout ---
            self._draw_readout(painter, cx, cy, radius, frac, value_color, muted)
        finally:
            painter.end()

    def _arc_rect(self, cx: float, cy: float, radius: float) -> QRectF:
        r = radius
        return QRectF(cx - r, cy - r, r * 2, r * 2)

    def _draw_ticks(self, painter, cx: float, cy: float, radius: float, color: QColor) -> None:
        import math as _m
        pen = QPen(color)
        pen.setWidthF(1.2)
        painter.setPen(pen)
        ticks = 24
        for i in range(ticks):
            # Ticks span the 270° arc.
            angle = _m.radians(225 - (i / (ticks - 1)) * 270)
            r1 = radius + 6
            r2 = radius + 11
            x1 = cx + _m.cos(angle) * r1
            y1 = cy - _m.sin(angle) * r1
            x2 = cx + _m.cos(angle) * r2
            y2 = cy - _m.sin(angle) * r2
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))

    def _draw_readout(self, painter, cx: float, cy: float, radius: float,
                      frac: float, value_color: QColor, muted: QColor) -> None:
        text_color = QColor(self._theme.text) if self._theme else QColor("#e5e7eb")
        # Big value.
        font = QFont("Segoe UI", int(max(14, radius / 3.2)))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(value_color)
        val_str = f"{self._displayed:.{self._decimals}f}{self._unit}"
        painter.drawText(QRectF(cx - radius, cy - radius / 1.4, radius * 2, radius),
                         Qt.AlignmentFlag.AlignCenter, val_str)
        # Title under the value.
        font2 = QFont("Segoe UI", 8)
        font2.setBold(True)
        painter.setFont(font2)
        painter.setPen(muted)
        painter.drawText(QRectF(cx - radius, cy + radius / 4, radius * 2, 20),
                         Qt.AlignmentFlag.AlignCenter, self._title.upper())
        # Subtitle (e.g. temperature, name) if provided.
        if self._subtitle:
            font3 = QFont("Segoe UI", 7)
            painter.setFont(font3)
            painter.setPen(QColor(muted))
            painter.drawText(QRectF(cx - radius, cy + radius / 4 + 16, radius * 2, 16),
                             Qt.AlignmentFlag.AlignCenter, self._subtitle)


def _blend(a: QColor, b: QColor, t: float) -> QColor:
    """Linear interpolation between two colours."""
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


__all__ = ["CircularGauge", "GaugeColoring"]
