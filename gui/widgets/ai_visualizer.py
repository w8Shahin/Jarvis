"""
AIVisualizer — the central "AI orb" status indicator.

A pulsing, particle-ringed orb that conveys NEXUS's current cognitive state:

* ``idle``    — slow breathing pulse, cool colour.
* ``listening`` — fast ripple, cyan, microphone-style waveform.
* ``thinking``  — spinning particle ring, hot colour, intensified glow.
* ``speaking``  — outward radiating waves in sync with speech cadence.
* ``alert``     — red flash.

State changes are driven by events (``brain.thinking``, ``speech.listening``,
...) so this widget never polls — it just reacts and animates.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPen

from .base import HudWidget


@dataclass
class _StateVisual:
    name: str
    primary: str
    pulse_speed: float      # Hz of the breathing pulse
    ring_speed: float       # ring rotation radians/sec
    glow: int               # base glow alpha
    wave_amp: float         # amplitude of radiating waves (0 = none)


_STATES: dict[str, _StateVisual] = {
    "idle":      _StateVisual("idle", "#22d3ee", 0.4, 0.3, 60, 0.0),
    "listening": _StateVisual("listening", "#67e8f9", 1.6, 1.2, 110, 0.6),
    "thinking":  _StateVisual("thinking", "#a78bfa", 2.4, 4.5, 150, 0.3),
    "speaking":  _StateVisual("speaking", "#34d399", 2.0, 2.0, 130, 1.0),
    "alert":     _StateVisual("alert", "#f87171", 3.0, 0.0, 180, 0.0),
}


class AIVisualizer(HudWidget):
    """The animated central AI orb."""

    def __init__(self, parent=None, *, theme=None, label: str = "STANDBY") -> None:
        super().__init__(parent, theme=theme)
        self._state_name = "idle"
        self._state = _STATES["idle"]
        self._label = label
        self._particles = _seed_particles(28)
        self._level = 0.4          # 0..1 mic/energy level
        self.add_target(self._tick)
        self.setMinimumSize(180, 180)

    # ------------------------------------------------------------------
    # State control
    # ------------------------------------------------------------------

    def set_state(self, state: str) -> None:
        if state in _STATES and state != self._state_name:
            self._state_name = state
            self._state = _STATES[state]
            self._label = state.upper()
            self.update()

    def set_level(self, level: float) -> None:
        """Set a 0..1 energy/mic level influencing amplitude & size."""
        self._level = max(0.0, min(1.0, level))

    @property
    def state(self) -> str:
        return self._state_name

    # ------------------------------------------------------------------
    # Animation
    # ------------------------------------------------------------------

    def _tick(self, t: float) -> None:
        # Animate particles around the ring.
        rotation = self._state.ring_speed * t
        for p in self._particles:
            p["phase"] = p["base_phase"] + rotation
            p["twinkle"] = 0.5 + 0.5 * math.sin(t * p["twinkle_speed"] + p["base_phase"])

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = self._painter()
        try:
            w, h = self.width(), self.height()
            cx, cy = w / 2.0, h / 2.0
            t = self._elapsed.elapsed() / 1000.0
            primary = QColor(self._state.primary)
            base_radius = min(w, h) / 2.0 - 24
            if base_radius <= 0:
                return

            # Breathing pulse modulates the orb radius and glow.
            pulse = 0.5 + 0.5 * math.sin(2 * math.pi * self._state.pulse_speed * t)
            orb_radius = base_radius * (0.62 + 0.06 * pulse + 0.10 * self._level)

            # 1) Outer ambient glow.
            glow_alpha = int(self._state.glow * (0.6 + 0.4 * pulse))
            painter.setBrush(self._glow(primary, cx, cy, base_radius + 24, alpha=glow_alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(cx - base_radius - 24, cy - base_radius - 24,
                                       (base_radius + 24) * 2, (base_radius + 24) * 2))

            # 2) Radiating waves (speaking / listening).
            if self._state.wave_amp > 0:
                self._draw_waves(painter, cx, cy, orb_radius, t, primary)

            # 3) Particle ring.
            self._draw_particles(painter, cx, cy, orb_radius, primary)

            # 4) Core orb (radial gradient: bright centre -> saturated edge).
            self._draw_core(painter, cx, cy, orb_radius, primary, pulse)

            # 5) Inner highlight (specular dot, off-centre).
            hl = QColor(255, 255, 255, int(120 + 80 * pulse))
            painter.setBrush(hl)
            painter.setPen(Qt.PenStyle.NoPen)
            hl_r = orb_radius * 0.22
            painter.drawEllipse(QRectF(cx - orb_radius * 0.35 - hl_r,
                                       cy - orb_radius * 0.35 - hl_r,
                                       hl_r * 2, hl_r * 2))

            # 6) State label under the orb.
            text_color = QColor(self._theme.text) if self._theme else QColor("#e5e7eb")
            muted = QColor(self._theme.text_muted) if self._theme else QColor("#64748b")
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.setPen(muted)
            painter.drawText(QRectF(0, h - 26, w, 20),
                             Qt.AlignmentFlag.AlignCenter, self._label)
        finally:
            painter.end()

    def _draw_waves(self, painter, cx, cy, base, t, color) -> None:
        """Concentric outward waves whose strength follows the level."""
        for i in range(3):
            phase = (t * 1.2 + i / 3.0) % 1.0
            r = base + 8 + phase * (base * 0.9) * self._state.wave_amp
            alpha = int(160 * (1 - phase) * self._state.wave_amp)
            c = QColor(color)
            c.setAlpha(alpha)
            pen = QPen(c)
            pen.setWidthF(1.5)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))

    def _draw_particles(self, painter, cx, cy, orb_radius, color) -> None:
        ring_radius = orb_radius + 14
        for p in self._particles:
            x = cx + math.cos(p["phase"]) * ring_radius
            y = cy + math.sin(p["phase"]) * ring_radius
            size = 1.5 + 2.0 * p["twinkle"]
            c = QColor(color)
            c.setAlpha(int(80 + 150 * p["twinkle"]))
            painter.setBrush(c)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(x - size, y - size, size * 2, size * 2))

    def _draw_core(self, painter, cx, cy, radius, color, pulse) -> None:
        from PySide6.QtGui import QRadialGradient
        grad = QRadialGradient(cx - radius * 0.3, cy - radius * 0.3, radius * 1.2)
        bright = QColor(min(255, color.red() + 80),
                        min(255, color.green() + 80),
                        min(255, color.blue() + 80))
        grad.setColorAt(0.0, bright)
        grad.setColorAt(0.6, color)
        dark = QColor(color)
        dark.setAlpha(180)
        grad.setColorAt(1.0, dark)
        painter.setBrush(grad)
        rim = QPen(QColor(255, 255, 255, int(40 + 60 * pulse)))
        rim.setWidthF(1.2)
        painter.setPen(rim)
        painter.drawEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))


def _seed_particles(n: int) -> list[dict]:
    rng = random.Random(42)  # deterministic so the ring looks stable
    return [
        {
            "base_phase": (i / n) * 2 * math.pi + rng.uniform(-0.1, 0.1),
            "phase": 0.0,
            "twinkle_speed": rng.uniform(0.8, 2.5),
            "twinkle": 1.0,
        }
        for i in range(n)
    ]


__all__ = ["AIVisualizer"]
