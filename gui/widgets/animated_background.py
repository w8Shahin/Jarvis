"""
AnimatedBackground — a slow-drifting particle field behind all panels.

This is the visual foundation of the NEXUS cinematic aesthetic. Hundreds of
tiny luminous dots drift at varying speeds, connected by faint lines when
proximate (constellation effect). The whole thing paints at low opacity so it
adds depth without overwhelming the HUD widgets layered on top.

The widget is fully transparent to mouse events so panels and widgets receive
input normally.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen

from ...core.logging_setup import get_logger
from ..themes.theme import Theme

_LOG = get_logger("Background")


@dataclass
class _Particle:
    x: float
    y: float
    vx: float      # pixels per second
    vy: float
    radius: float
    brightness: float  # 0..1


class AnimatedBackground:
    """Owns and paints a particle constellation field.

    This is a *mixin-style* class rather than a QWidget, because the background
    must be painted *behind* the main window's child widgets (by the main
    window's own ``paintEvent``). We expose :meth:`paint` for that.
    """

    #: Connect particles whose centres are closer than this (pixels).
    LINK_DISTANCE: float = 120.0
    #: Maximum particles (performance cap).
    MAX_PARTICLES: int = 90
    #: Base drift speed factor (pixels/sec at 1920px width).
    SPEED_FACTOR: float = 12.0

    def __init__(self, theme: Theme) -> None:
        self._theme = theme
        self._particles: list[_Particle] = []
        self._tick = 0.0
        self._seed()

    def resize(self, w: int, h: int) -> None:
        """Re-seed particles for the new viewport."""
        if w < 10 or h < 10:
            return
        self._w = w
        self._h = h
        self._seed()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme

    # ------------------------------------------------------------------

    def _seed(self) -> None:
        w = getattr(self, "_w", 1200)
        h = getattr(self, "_h", 800)
        rng = random.Random(42)
        count = min(self.MAX_PARTICLES, max(30, int(w * h / 18000)))
        self._particles = [
            _Particle(
                x=rng.uniform(0, w),
                y=rng.uniform(0, h),
                vx=(rng.uniform(-0.4, 0.4)) * self.SPEED_FACTOR,
                vy=(rng.uniform(-0.4, 0.4)) * self.SPEED_FACTOR,
                radius=rng.uniform(0.8, 2.0),
                brightness=rng.uniform(0.3, 1.0),
            )
            for _ in range(count)
        ]

    def advance(self, dt: float) -> None:
        """Move particles forward by *dt* seconds. Call each frame."""
        self._tick += dt
        w = getattr(self, "_w", 1200)
        h = getattr(self, "_h", 800)
        for p in self._particles:
            p.x += p.vx * dt
            p.y += p.vy * dt
            # Wrap around edges.
            if p.x < -10:
                p.x = w + 10
            elif p.x > w + 10:
                p.x = -10
            if p.y < -10:
                p.y = h + 10
            elif p.y > h + 10:
                p.y = -10

    def paint(self, painter: QPainter) -> None:
        """Paint the particle field. Caller provides the active painter."""
        primary = QColor(self._theme.primary)
        link_pen = QPen(QColor(primary))
        link_pen.setWidthF(0.6)

        # 1) Connection lines.
        pts = self._particles
        n = len(pts)
        link_dist_sq = self.LINK_DISTANCE * self.LINK_DISTANCE
        for i in range(n):
            pi = pts[i]
            for j in range(i + 1, n):
                pj = pts[j]
                dx = pi.x - pj.x
                dy = pi.y - pj.y
                dist_sq = dx * dx + dy * dy
                if dist_sq < link_dist_sq:
                    # Alpha fades with distance.
                    alpha = int(35 * (1.0 - math.sqrt(dist_sq) / self.LINK_DISTANCE))
                    c = QColor(primary)
                    c.setAlpha(max(0, alpha))
                    link_pen.setColor(c)
                    painter.setPen(link_pen)
                    painter.drawLine(QPointF(pi.x, pi.y), QPointF(pj.x, pj.y))

        # 2) Particles.
        painter.setPen(Qt.PenStyle.NoPen)
        for p in pts:
            # Subtle brightness pulse.
            pulse = 0.7 + 0.3 * math.sin(self._tick * 0.8 + p.x * 0.01)
            alpha = int(55 * p.brightness * pulse)
            c = QColor(primary)
            c.setAlpha(max(0, min(255, alpha)))
            painter.setBrush(c)
            painter.drawEllipse(QPointF(p.x, p.y), p.radius, p.radius)

        # 3) A handful of larger "star" particles for depth.
        for p in pts[: max(1, len(pts) // 10)]:
            glow_c = QColor(primary)
            glow_c.setAlpha(int(18 * p.brightness))
            painter.setBrush(glow_c)
            painter.drawEllipse(QPointF(p.x, p.y), p.radius * 4, p.radius * 4)


__all__ = ["AnimatedBackground"]
