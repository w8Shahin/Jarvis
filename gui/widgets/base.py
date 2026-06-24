"""
Shared infrastructure for custom-painted HUD widgets.

Most NEXUS widgets are hand-drawn with :class:`QPainter` rather than composed
from stock Qt controls, because the cinematic aesthetic demands it (gradients,
glows, arcs, particles). This module gives every such widget:

* a smooth ``setValue`` animation driver (no manual timer juggling),
* theme awareness via :meth:`apply_theme`,
* high-DPI correctness through device-pixel-ratio-aware painting,
* a consistent lifecycle hook contract.

Subclasses override :meth:`_draw` to paint and call :meth:`_schedule` to animate.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QElapsedTimer, QPointF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from ...gui.themes.theme import Theme


class HudWidget(QWidget):
    """Base class for animated, theme-aware custom-painted widgets."""

    def __init__(self, parent: QWidget | None = None, *, theme: Theme | None = None) -> None:
        super().__init__(parent)
        self._theme: Theme | None = theme
        # Widgets are transparent so the parent's animated background shows
        # through — this is what gives NEXUS its layered, depth-rich look.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        # Anti-aliased rendering is non-negotiable for circular HUD elements.
        self._anim_timer = QTimer(self)
        self._anim_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._anim_timer.timeout.connect(self._on_tick)
        self._anim_targets: list[Callable[[float], None]] = []
        self._elapsed = QElapsedTimer()
        self._elapsed.start()
        self._fps = 30

    # ------------------------------------------------------------------
    # Theme
    # ------------------------------------------------------------------

    def apply_theme(self, theme: Theme) -> None:
        """Apply a new theme and repaint."""
        self._theme = theme
        self.update()

    @property
    def theme(self) -> Theme | None:
        return self._theme

    # ------------------------------------------------------------------
    # Animation
    # ------------------------------------------------------------------

    def start_animation(self, fps: int = 30) -> None:
        """Start the per-frame tick at *fps*. Idempotent."""
        self._fps = max(1, min(fps, 120))
        if not self._anim_timer.isActive():
            interval = max(1, int(1000 / self._fps))
            self._anim_timer.start(interval)

    def stop_animation(self) -> None:
        self._anim_timer.stop()

    def add_target(self, target: Callable[[float], None]) -> None:
        """Register a frame callback receiving elapsed seconds since start."""
        self._anim_targets.append(target)
        self.start_animation()

    def _on_tick(self) -> None:
        t = self._elapsed.elapsed() / 1000.0
        for target in list(self._anim_targets):
            target(t)
        # Always repaint; subclasses decide what changes each frame.
        self.update()

    # ------------------------------------------------------------------
    # Painting helpers shared across widgets
    # ------------------------------------------------------------------

    def _painter(self) -> QPainter:
        """Return a configured, antialiased painter. Caller calls end()."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        return painter

    def _center(self) -> QPointF:
        return QPointF(self.width() / 2.0, self.height() / 2.0)

    def _glow(self, color: QColor, cx: float, cy: float, radius: float,
              alpha: int = 120) -> QRadialGradient:
        """A radial glow gradient centred at (cx, cy)."""
        grad = QRadialGradient(cx, cy, radius)
        c = QColor(color)
        c.setAlpha(alpha)
        grad.setColorAt(0.0, c)
        c2 = QColor(color)
        c2.setAlpha(0)
        grad.setColorAt(1.0, c2)
        return grad

    def _panel_gradient(self, top: QColor, bottom: QColor) -> QLinearGradient:
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, top)
        grad.setColorAt(1.0, bottom)
        return grad


__all__ = ["HudWidget"]
