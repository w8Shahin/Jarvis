"""
MicrophoneLevel — animated audio level / waveform indicator.

Renders a vertical-bar equaliser that reacts to a 0..1 mic level. Designed to
sit in the speech panel and confirm visually that NEXUS is hearing the user.

Even without a live microphone yet (Module 2), the widget accepts an external
level via :meth:`set_level` so it can be driven by any source.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor

from .base import HudWidget


class MicrophoneLevel(HudWidget):
    """A reactive equaliser-style microphone level meter."""

    def __init__(self, bars: int = 24, parent=None, *, theme=None) -> None:
        super().__init__(parent, theme=theme)
        self._bars = bars
        self._level = 0.0
        # Each bar has a smoothed height for organic motion.
        self._heights = [0.0] * bars
        # Phase offsets so bars don't move in lock-step.
        self._phases = [i * 0.45 for i in range(bars)]
        self.add_target(self._tick)
        self.setMinimumHeight(60)

    # ------------------------------------------------------------------

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, level))

    def set_active(self, active: bool) -> None:
        """When inactive the bars decay to a calm baseline ripple."""
        self._active = active

    def __init_subclass__(cls, **kw):  # pragma: no cover
        super().__init_subclass__(**kw)

    _active: bool = True

    # ------------------------------------------------------------------

    def _tick(self, t: float) -> None:
        target = self._level if self._active else 0.05
        for i, h in enumerate(self._heights):
            # Per-bar wobble gives a natural sound-wave feel.
            wobble = 0.15 * (0.5 + 0.5 * math.sin(t * 6 + self._phases[i]))
            # Centre bars react more strongly than edges (mirrors real spectra).
            centre_weight = 1.0 - abs((i / max(self._bars - 1, 1)) - 0.5) * 1.2
            centre_weight = max(0.2, centre_weight)
            bar_target = target * (0.7 + wobble) * centre_weight
            # Ease toward the target.
            self._heights[i] += (bar_target - h) * 0.25

    def paintEvent(self, _event) -> None:
        painter = self._painter()
        try:
            w, h = self.width(), self.height()
            primary = QColor(self._theme.primary) if self._theme else QColor("#22d3ee")
            accent = QColor(self._theme.accent) if self._theme else QColor("#67e8f9")
            muted = QColor(self._theme.text_muted) if self._theme else QColor("#475569")

            gap = 3
            total_gap = gap * (self._bars - 1)
            bar_w = max(2, (w - total_gap) / self._bars)
            base_y = h - 2.0

            for i, frac in enumerate(self._heights):
                x = i * (bar_w + gap)
                bar_h = max(2.0, frac * (h - 6))
                # Colour blends primary->accent with height.
                t = min(1.0, frac * 1.4)
                col = QColor(
                    int(primary.red() + (accent.red() - primary.red()) * t),
                    int(primary.green() + (accent.green() - primary.green()) * t),
                    int(primary.blue() + (accent.blue() - primary.blue()) * t),
                )
                painter.setBrush(col)
                painter.setPen(Qt.PenStyle.NoPen)
                rect = QRectF(x, base_y - bar_h, bar_w, bar_h)
                painter.drawRoundedRect(rect, bar_w / 2, bar_w / 2)

            # Baseline line.
            painter.setPen(muted)
            painter.drawLine(0, int(base_y), w, int(base_y))
        finally:
            painter.end()


__all__ = ["MicrophoneLevel"]
