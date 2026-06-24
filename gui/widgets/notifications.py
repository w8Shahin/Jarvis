"""
Toast notifications.

:class:`Notification` is a small dataclass payload. The :class:`ToastManager`
listens to the ``gui.notification`` topic on the EventBus and raises animated
toast cards that stack in the corner of the main window, then auto-dismiss.

Toasts are theme-aware and severity-coloured (info/success/warning/danger).
They are real, fully-functional widgets — fade in/out driven by a property
animation, click-to-dismiss, and capped to a sane on-screen count.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QWidget

from ...core.events import Event, EventBus
from ..themes.theme import Theme, build_stylesheet


class Severity(str, Enum):
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    DANGER = "danger"


@dataclass(frozen=True)
class Notification:
    """A user-facing notification."""
    title: str
    message: str = ""
    severity: Severity = Severity.INFO
    timeout_ms: int = 4500

    def as_event(self, source: str = "system") -> Event:
        return Event(topic="gui.notification", payload=self, source=source)


# ---------------------------------------------------------------------------
# Single toast card
# ---------------------------------------------------------------------------

class ToastCard(QWidget):
    """One floating notification card."""

    def __init__(self, notification: Notification, theme: Theme,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.notification = notification
        self._theme = theme
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._object_for_severity()

        self.title_lbl = QLabel(notification.title, self)
        self.title_lbl.setObjectName("PanelTitle")
        self.title_lbl.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.msg_lbl = QLabel(notification.message, self)
        self.msg_lbl.setObjectName("Muted")
        self.msg_lbl.setWordWrap(True)
        self._layout()
        self._apply_style()
        self.adjustSize()
        # Fade-in.
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity)
        self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
        self._fade.setDuration(220)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.start()

        # Slide offset used by the manager when stacking.
        self._target_rect = QRect(0, 0, 320, 90)

        # Auto-dismiss timer.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        self._timer.start(notification.timeout_ms)

    def _object_for_severity(self) -> None:
        sev = self.notification.severity
        obj = {
            Severity.INFO: "ToastInfo",
            Severity.SUCCESS: "ToastSuccess",
            Severity.WARNING: "ToastWarning",
            Severity.DANGER: "ToastDanger",
        }[sev]
        self.setObjectName(obj)

    def _layout(self) -> None:
        self.setFixedWidth(320)
        self.title_lbl.setGeometry(16, 12, 288, 22)
        self.msg_lbl.setGeometry(16, 34, 288, 48)

    def _apply_style(self) -> None:
        self.setStyleSheet(build_stylesheet(self._theme))

    def mousePressEvent(self, _event) -> None:  # noqa: D401
        self.dismiss()

    def set_target_rect(self, rect: QRect) -> None:
        self._target_rect = rect

    def dismiss(self) -> None:
        """Fade out then close."""
        if self._fade.state() == QPropertyAnimation.State.Running:
            self._fade.stop()
        self._fade.setDuration(250)
        self._fade.setStartValue(self._opacity.opacity())
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self.close)
        self._fade.start()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(self._theme.surface)
        bg.setAlpha(245)
        p.setBrush(bg)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 10, 10)
        # Severity accent stripe (left).
        accent = QColor(self._severity_color())
        p.setBrush(accent)
        p.drawRoundedRect(0, 0, 4, self.height(), 2, 2)
        p.end()

    def _severity_color(self) -> str:
        sev = self.notification.severity
        if sev == Severity.SUCCESS:
            return self._theme.success
        if sev == Severity.WARNING:
            return self._theme.warning
        if sev == Severity.DANGER:
            return self._theme.danger
        return self._theme.primary


# ---------------------------------------------------------------------------
# ToastManager — owns the stack and listens to the bus
# ---------------------------------------------------------------------------

class ToastManager:
    """Stacks toast notifications in a corner of *host*.

    Subscribes to ``gui.notification`` on the EventBus. Callers can also use
    :meth:`show` directly.
    """

    MAX_ON_SCREEN = 4

    def __init__(self, event_bus: EventBus, host: QWidget, theme: Theme,
                 *, margin: int = 16, gap: int = 10) -> None:
        self._bus = event_bus
        self._host = host
        self._theme = theme
        self._margin = margin
        self._gap = gap
        self._active: list[ToastCard] = []
        # Subscribe (strong ref; the lambda captures self).
        self._bus.subscribe("gui.notification", self._on_event)

    def _on_event(self, event: Event) -> None:
        payload = event.payload
        if isinstance(payload, Notification):
            self.show(payload)
        elif isinstance(payload, dict):  # tolerant
            self.show(Notification(**payload))

    # ------------------------------------------------------------------

    def show(self, notification: Notification) -> ToastCard:
        # Evict oldest if we're full.
        while len(self._active) >= self.MAX_ON_SCREEN:
            oldest = self._active.pop(0)
            oldest.dismiss()
        card = ToastCard(notification, self._theme, self._host)
        card.destroyed.connect(lambda _=None, c=card: self._on_destroyed(c))
        self._active.append(card)
        self._relayout()
        card.show()
        return card

    def _on_destroyed(self, card: ToastCard) -> None:
        if card in self._active:
            self._active.remove(card)
        self._relayout()

    def _relayout(self) -> None:
        """Position active toasts stacked in the bottom-right of the host."""
        host_rect = self._host.rect()
        y = host_rect.bottom() - self._margin
        for card in reversed(self._active):
            h = max(card.sizeHint().height(), 80)
            w = card.width()
            x = host_rect.right() - w - self._margin
            y -= h + self._gap
            card.move(x, y)
            card.set_target_rect(QRect(x, y, w, h))

    def all(self) -> Iterable[ToastCard]:
        return list(self._active)


__all__ = ["Notification", "Severity", "ToastCard", "ToastManager"]
