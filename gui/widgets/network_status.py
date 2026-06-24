"""
NetworkStatusWidget — a compact readout for upload/download throughput and
online status. Designed to fit in a :class:`DashboardPanel`.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from ..themes.theme import Theme
from ...system.monitors import NetworkSample


class NetworkStatusWidget(QWidget):
    """Shows download/upload speeds and online indicator."""

    def __init__(self, parent: QWidget | None = None, *, theme: Theme | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._sample: NetworkSample | None = None
        self.setMinimumSize(160, 70)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

    def set_sample(self, sample: NetworkSample) -> None:
        self._sample = sample
        self.update()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            w, h = self.width(), self.height()
            text = QColor(self._theme.text) if self._theme else QColor("#e5e7eb")
            accent = QColor(self._theme.accent) if self._theme else QColor("#67e8f9")
            muted = QColor(self._theme.text_muted) if self._theme else QColor("#64748b")
            success = QColor(self._theme.success) if self._theme else QColor("#34d399")
            danger = QColor(self._theme.danger) if self._theme else QColor("#f87171")

            s = self._sample
            if not s:
                painter.setFont(QFont("Segoe UI", 9))
                painter.setPen(muted)
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Waiting…")
                return

            # Online indicator dot.
            dot_color = success if s.is_online else danger
            painter.setBrush(dot_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(10, 10, 8, 8)
            status = "Online" if s.is_online else "Offline"
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            painter.setPen(muted)
            painter.drawText(24, 19, status)

            # Download (big).
            painter.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
            painter.setPen(accent)
            dl = s.download_mb_s
            dl_str = f"{dl:.1f} MB/s" if dl >= 0.1 else f"{dl * 1024:.0f} KB/s"
            painter.drawText(QRectF(10, 28, w - 20, 22), Qt.AlignmentFlag.AlignLeft, dl_str)

            # Upload (smaller).
            painter.setFont(QFont("Segoe UI", 10))
            painter.setPen(text)
            ul = s.upload_mb_s
            ul_str = f"↑ {ul:.1f} MB/s" if ul >= 0.1 else f"↑ {ul * 1024:.0f} KB/s"
            painter.drawText(QRectF(10, 50, w - 20, 18), Qt.AlignmentFlag.AlignLeft, ul_str)
        finally:
            painter.end()


__all__ = ["NetworkStatusWidget"]
