"""
Settings dialog.

A modal window for changing application settings at runtime. In Module 1 the
dialog exposes theme mode (dark / light / ultra) and accent palette selection.
Future modules will add sections for speech, automation, security, etc.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, pyqtSignal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...core.config import ConfigService
from ...core.events import EventBus
from ...core.logging_setup import get_logger
from ..themes.theme import PALETTES, VALID_MODES, Theme, build_theme, build_stylesheet

_LOG = get_logger("Settings")


class SettingsWindow(QDialog):
    """Theme and accent palette settings dialog.

    Signals
    -------
    theme_applied(str):
        Emitted with the new theme mode id when the user applies a change.
    """

    theme_applied = pyqtSignal(str)

    def __init__(
        self,
        config: ConfigService,
        event_bus: EventBus,
        current_theme: Theme,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._bus = event_bus
        self._current_theme = current_theme
        self.setWindowTitle("NEXUS Settings")
        self.setMinimumSize(380, 420)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)
        self._build_ui()
        self._apply_theme(current_theme)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(16)

        # Title.
        title = QLabel("Settings")
        title.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        layout.addWidget(title)

        # --- Theme mode ---
        layout.addWidget(QLabel("Theme Mode"))
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self._mode_group = QButtonGroup(self)
        for mode in VALID_MODES:
            btn = QPushButton(mode.capitalize())
            btn.setCheckable(True)
            btn.setObjectName("Primary" if mode == self._current_theme.id else "")
            btn.setFixedHeight(32)
            if mode == self._current_theme.id:
                btn.setChecked(True)
            self._mode_group.addButton(btn)
            self._mode_group.setId(btn, VALID_MODES.index(mode))
            mode_row.addWidget(btn)
        layout.addLayout(mode_row)

        # --- Accent palette ---
        layout.addWidget(QLabel("Accent Palette"))
        accent_row = QHBoxLayout()
        accent_row.setSpacing(10)
        self._accent_group = QButtonGroup(self)
        for name, palette in PALETTES.items():
            btn = _ColorSwatchButton(name, palette.primary, parent=self)
            btn.setCheckable(True)
            btn.setChecked(name == self._current_theme.palette.name)
            self._accent_group.addButton(btn)
            self._accent_group.setId(btn, list(PALETTES.keys()).index(name))
            btn.clicked.connect(lambda _, n=name: self._accent_group.button(
                list(PALETTES.keys()).index(n)).setChecked(True))
            accent_row.addWidget(btn)
        accent_row.addStretch()
        layout.addLayout(accent_row)

        layout.addStretch()

        # --- Apply / Close ---
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._apply_btn = QPushButton("Apply")
        self._apply_btn.setObjectName("Primary")
        self._apply_btn.clicked.connect(self._apply)
        btn_row.addWidget(self._apply_btn)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _apply_theme(self, theme: Theme) -> None:
        self._current_theme = theme
        self.setStyleSheet(build_stylesheet(theme))

    def _apply(self) -> None:
        mode_idx = self._mode_group.checkedId()
        accent_idx = self._accent_group.checkedId()
        if mode_idx < 0:
            mode_idx = VALID_MODES.index(self._current_theme.id)
        if accent_idx < 0:
            accent_idx = list(PALETTES.keys()).index(self._current_theme.palette.name)

        mode = VALID_MODES[mode_idx]
        accent = list(PALETTES.keys())[accent_idx]
        self._config.set("app.theme", mode)
        self._config.set("app.accent", accent)
        theme = build_theme(mode, accent)
        self._apply_theme(theme)
        self.theme_applied.emit(mode)
        _LOG.info("Settings applied: mode={}, accent={}", mode, accent)


class _ColorSwatchButton(QPushButton):
    """A small circle button showing a palette's primary colour."""

    def __init__(self, name: str, color_hex: str, parent=None) -> None:
        super().__init__(parent)
        self._name = name
        self._color = QColor(color_hex)
        self.setFixedSize(32, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(name.capitalize())
        self.setCheckable(True)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self._color
        if self.isChecked():
            # Draw ring highlight.
            painter.setBrush(c)
            pen = QPen(c.lighter(140))
            pen.setWidthF(2)
            painter.setPen(pen)
        else:
            painter.setBrush(c)
            painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(4, 4, 24, 24)

        # Name below.
        painter.setPen(QColor("#94a3b8"))
        painter.setFont(QFont("Segoe UI", 6))
        painter.drawText(0, 38, 32, 12, Qt.AlignmentFlag.AlignCenter, self._name)
        painter.end()


__all__ = ["SettingsWindow"]
