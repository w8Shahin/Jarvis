"""
Dashboard panels — themed containers with drag-and-drop reordering.

Each :class:`DashboardPanel` is a rounded, semi-transparent QFrame that wraps
one content widget (a gauge, clock, weather display, etc.). Panels can be:

* **Dragged** by their title bar to reorder within a :class:`PanelGrid`.
* **Pinned / unpinned** via a context menu (pinned panels can't be dragged).
* **Collapsed** to show only the title bar, saving vertical space.

The :class:`PanelGrid` manages a vertical list of panels, handling drag events,
layout persistence (serialises the panel order as a list of IDs), and smooth
reordering animations via ``QPropertyAnimation``.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    QMimeData,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PySide6.QtGui import QAction, QColor, QDragEnterEvent, QDropEvent, QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from ...core.logging_setup import get_logger
from ..themes.theme import Theme, build_stylesheet

_LOG = get_logger("Panels")

_MIME_TYPE = "application/x-nexus-panel-id"


# ---------------------------------------------------------------------------
# Single panel card
# ---------------------------------------------------------------------------

class DashboardPanel(QFrame):
    """A themed, draggable card that wraps one content widget.

    Parameters
    ----------
    panel_id:
        Unique identifier used for drag-and-drop and layout persistence.
    title:
        Text shown in the title bar.
    content:
        The widget displayed inside the panel body.
    """

    def __init__(
        self,
        panel_id: str,
        title: str,
        content: QWidget,
        parent: QWidget | None = None,
        *,
        theme: Theme | None = None,
    ) -> None:
        super().__init__(parent)
        self._panel_id = panel_id
        self._theme = theme
        self._collapsed = False
        self._pinned = False

        self.setObjectName("Panel")
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._build_ui(title, content)

        # Drag source tracking.
        self._drag_start_pos: QPoint | None = None
        self.setMinimumWidth(140)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def _build_ui(self, title: str, content: QWidget) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(6)

        # Title bar.
        title_bar = QWidget()
        title_bar.setFixedHeight(22)
        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(6)

        self._title_label = QLabel(title)
        self._title_label.setObjectName("PanelTitle")
        self._title_label.setCursor(Qt.CursorShape.OpenHandCursor)
        title_layout.addWidget(self._title_label)
        title_layout.addStretch()

        self._pin_indicator = QLabel("📌" if self._pinned else "")
        self._pin_indicator.setFixedWidth(16)
        title_layout.addWidget(self._pin_indicator)

        layout.addWidget(title_bar)

        # Content body.
        self._content = content
        self._content_layout = QVBoxLayout()
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.addWidget(self._content)
        layout.addLayout(self._content_layout)

    # ------------------------------------------------------------------
    # Theme
    # ------------------------------------------------------------------

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.setStyleSheet(build_stylesheet(theme))
        # Propagate to HudWidget children.
        if hasattr(self._content, "apply_theme"):
            self._content.apply_theme(theme)
        self.update()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def panel_id(self) -> str:
        return self._panel_id

    @property
    def is_collapsed(self) -> bool:
        return self._collapsed

    @property
    def is_pinned(self) -> bool:
        return self._pinned

    @property
    def content(self) -> QWidget:
        return self._content

    # ------------------------------------------------------------------
    # Collapse / pin
    # ------------------------------------------------------------------

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self._content.setVisible(not collapsed)
        # Collapse indicator in title.
        arrow = "▾" if not collapsed else "▸"
        self._title_label.setText(f"{arrow}  {self._title_label.text().lstrip('▸▾ ')}")

    def set_pinned(self, pinned: bool) -> None:
        self._pinned = pinned
        self._pin_indicator.setText("📌" if pinned else "")

    # ------------------------------------------------------------------
    # Context menu
    # ------------------------------------------------------------------

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        toggle_collapse = QAction("Collapse" if not self._collapsed else "Expand", self)
        toggle_collapse.triggered.connect(lambda: self.set_collapsed(not self._collapsed))
        menu.addAction(toggle_collapse)

        toggle_pin = QAction("Pin" if not self._pinned else "Unpin", self)
        toggle_pin.triggered.connect(lambda: self.set_pinned(not self._pinned))
        menu.addAction(toggle_pin)

        menu.exec(self.mapToGlobal(pos))

    # ------------------------------------------------------------------
    # Drag support
    # ------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (event.button() == Qt.MouseButton.LeftButton
                and not self._pinned
                and self._title_label.geometry().contains(event.position().toPoint())):
            self._drag_start_pos = event.position().toPoint()
            self._title_label.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (self._drag_start_pos is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            if (event.position().toPoint() - self._drag_start_pos).manhattanLength() >= QApplication.startDragDistance():
                self._start_drag()
                self._drag_start_pos = None
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_start_pos = None
        self._title_label.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

    def _start_drag(self) -> None:
        drag = QApplication.instance().mouseButtons()  # type: ignore
        mime = QMimeData()
        mime.setData(_MIME_TYPE, self._panel_id.encode("utf-8"))
        # We use a lightweight drag — no heavy pixmap for performance.
        from PySide6.QtGui import QDrag
        d = QDrag(self)
        d.setMimeData(mime)
        d.exec(Qt.DropAction.MoveAction)


# ---------------------------------------------------------------------------
# PanelGrid — the drop target that manages ordering
# ---------------------------------------------------------------------------

class PanelGrid(QFrame):
    """A vertical list of :class:`DashboardPanel` instances with drag-and-drop
    reordering, layout persistence, and smooth swap animations.

    Parameters
    ----------
    orientation:
        ``"vertical"`` (default) stacks panels top-to-bottom.
        ``"horizontal"`` lays them out left-to-right.
    """

    panel_moved = pyqtSignal()  # emitted after any reorder

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        theme: Theme | None = None,
        orientation: str = "vertical",
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._orientation = orientation
        self._panels: list[DashboardPanel] = []

        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.Shape.NoFrame)

        if orientation == "horizontal":
            self._layout = QHBoxLayout(self)
        else:
            self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)

    # ------------------------------------------------------------------
    # Panel management
    # ------------------------------------------------------------------

    def add_panel(self, panel: DashboardPanel) -> None:
        """Append a panel to the grid."""
        if self._theme:
            panel.apply_theme(self._theme)
        self._panels.append(panel)
        self._layout.addWidget(panel)

    def insert_panel(self, index: int, panel: DashboardPanel) -> None:
        index = max(0, min(index, len(self._panels)))
        self._panels.insert(index, panel)
        self._layout.insertWidget(index, panel)

    def remove_panel(self, panel_id: str) -> DashboardPanel | None:
        for i, p in enumerate(self._panels):
            if p.panel_id == panel_id:
                self._panels.pop(i)
                self._layout.removeWidget(p)
                p.setParent(None)
                return p
        return None

    def panel_order(self) -> list[str]:
        """Return the current panel IDs in display order."""
        return [p.panel_id for p in self._panels]

    def set_panel_order(self, order: list[str]) -> None:
        """Reorder panels to match *order*. Unknown IDs are skipped."""
        indexed = {p.panel_id: p for p in self._panels}
        for i, pid in enumerate(order):
            panel = indexed.get(pid)
            if panel and self._panels[i] is not panel:
                self._panels.remove(panel)
                self._panels.insert(i, panel)
                self._layout.removeWidget(panel)
                self._layout.insertWidget(i, panel)

    def get_panel(self, panel_id: str) -> DashboardPanel | None:
        for p in self._panels:
            if p.panel_id == panel_id:
                return p
        return None

    def all_panels(self) -> list[DashboardPanel]:
        return list(self._panels)

    # ------------------------------------------------------------------
    # Theme
    # ------------------------------------------------------------------

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        for panel in self._panels:
            panel.apply_theme(theme)

    # ------------------------------------------------------------------
    # Drag and drop
    # ------------------------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(_MIME_TYPE):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasFormat(_MIME_TYPE):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
            # Highlight drop target area.
            self.update()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if not mime.hasFormat(_MIME_TYPE):
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

        dragged_id = bytes(mime.data(_MIME_TYPE)).decode("utf-8")
        # Find the insertion index based on mouse Y (or X for horizontal).
        drop_pos = event.position().toPoint()
        insert_idx = self._drop_index(drop_pos)

        # Find the dragged panel in our list.
        dragged_idx = None
        for i, p in enumerate(self._panels):
            if p.panel_id == dragged_id:
                dragged_idx = i
                break
        if dragged_idx is None:
            return

        # Move the panel widget in the layout.
        panel = self._panels.pop(dragged_idx)
        self._layout.removeWidget(panel)
        insert_idx = max(0, min(insert_idx, len(self._panels)))
        self._panels.insert(insert_idx, panel)
        self._layout.insertWidget(insert_idx, panel)

        self.panel_moved.emit()
        _LOG.debug("Panel '{}' moved to index {}", dragged_id, insert_idx)

    def _drop_index(self, pos: QPoint) -> int:
        """Return the index where a drop at *pos* should insert."""
        if not self._panels:
            return 0
        if self._orientation == "horizontal":
            for i, p in enumerate(self._panels):
                mid = p.geometry().left() + p.geometry().width() // 2
                if pos.x() < mid:
                    return i
            return len(self._panels)
        else:
            for i, p in enumerate(self._panels):
                mid = p.geometry().top() + p.geometry().height() // 2
                if pos.y() < mid:
                    return i
            return len(self._panels)

    def paintEvent(self, _event) -> None:
        """Override to make the grid background transparent."""
        # Default QFrame paints its background; we want full transparency
        # so the animated background shows through.
        pass


__all__ = ["DashboardPanel", "PanelGrid"]
