"""
Main NEXUS window.

This is the top-level frameless shell that hosts:
* the animated particle background,
* a custom title bar (drag-to-move, minimise, settings, close),
* a left sidebar with the AI orb + speech indicator,
* the central dashboard grid of draggable panels,
* a top status bar with connection / theme info,
* toast notifications.

The window subscribes to EventBus topics so data flows automatically from
system monitors and API providers into the HUD widgets without any polling
from the GUI side.
"""

from __future__ import annotations

import sys
from typing import Any

from PySide6.QtCore import (
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.config import ConfigService
from ..core.constants import APP_NAME, APP_VERSION, Topics
from ..core.events import EventBus
from ..core.logging_setup import get_logger
from ..gui.themes.theme import Theme, build_stylesheet
from ..gui.widgets import (
    AIVisualizer,
    AnimatedBackground,
    CalendarWidget,
    CircularGauge,
    ClockWidget,
    MicrophoneLevel,
    NetworkStatusWidget,
    Notification,
    Severity,
    ToastManager,
    WeatherWidget,
)
from ..gui.panels.dashboard import DashboardPanel, PanelGrid
from ..api.weather import WeatherSnapshot

_LOG = get_logger("MainWindow")

#: Default window geometry.
_DEFAULT_W, _DEFAULT_H = 1280, 820
_MIN_W, _MIN_H = 960, 640


# ---------------------------------------------------------------------------
# Custom title bar (frameless-window drag)
# ---------------------------------------------------------------------------

class _TitleBar(QFrame):
    """Custom draggable title bar for the frameless NEXUS window."""

    def __init__(self, parent: QMainWindow, theme: Theme | None = None) -> None:
        super().__init__(parent)
        self._window = parent
        self._theme = theme
        self.setObjectName("TitleBar")
        self.setFixedHeight(36)
        self.setContentsMargins(0, 0, 0, 0)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(6)

        # App title.
        self._title = QLabel(f"  {APP_NAME}")
        self._title.setObjectName("PanelTitle")
        self._title.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        layout.addWidget(self._title)

        layout.addStretch()

        # Window control buttons.
        btn_style = "QToolButton#WindowBtn"
        for action_id, tooltip, obj_name in [
            ("settings", "Settings", "WindowBtn"),
            ("minimise", "Minimise", "WindowBtn"),
            ("close", "Close", "WindowBtn closeBtn"),
        ]:
            btn = QPushButton("─" if action_id == "minimise" else
                              ("×" if action_id == "close" else "⚙"),
                              self)
            btn.setObjectName(obj_name)
            btn.setFixedSize(30, 28)
            btn.setToolTip(tooltip)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(
                lambda _, aid=action_id: self._on_button(aid)
            )
            layout.addWidget(btn)

        # Drag tracking.
        self._drag_pos: QPoint | None = None

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.setStyleSheet(build_stylesheet(theme))

    def _on_button(self, action_id: str) -> None:
        win = self._window
        if action_id == "close":
            win.close()
        elif action_id == "minimise":
            win.showMinimized()
        elif action_id == "settings":
            win._open_settings()  # type: ignore[attr-defined]

    # --- Drag to move (frameless windows) ---

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._window.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._window.isMaximized():
                self._window.showNormal()
            else:
                self._window.showMaximized()
        super().mouseDoubleClickEvent(event)


# ---------------------------------------------------------------------------
# Main Window
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    """The NEXUS desktop shell.

    Parameters
    ----------
    config:
        Application configuration service.
    event_bus:
        Central event bus connecting all subsystems.
    theme:
        Initial resolved theme.
    """

    def __init__(
        self,
        config: ConfigService,
        event_bus: EventBus,
        theme: Theme,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._bus = event_bus
        self._theme = theme

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(_MIN_W, _MIN_H)
        self.resize(_DEFAULT_W, _DEFAULT_H)

        # Frameless on config; fall back gracefully.
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Window
        )
        if self._config.get("app.always_on_top", False):
            self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)

        # Opacity.
        self.setWindowOpacity(self._config.get("gui.window_opacity", 0.96))

        # Build the UI structure.
        self._build_ui()
        self._apply_theme(theme)
        self._wire_events()
        self._subscribe_system_events()

        # Background animation timer (paintEvent-based).
        self._bg_timer = QTimer(self)
        self._bg_timer.timeout.connect(self._advance_background)
        self._bg_timer.start(int(1000 / self._config.get("gui.animation_fps", 30)))
        self._last_bg_time = 0.0

        _LOG.info("MainWindow created ({}x{})", _DEFAULT_W, _DEFAULT_H)

        # Expose _open_settings for title bar button.
        self._open_settings = self._show_settings_dialog

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        """Assemble the visual hierarchy."""

        # Central widget — owns the layout.
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Title bar.
        self._title_bar = _TitleBar(self, self._theme)
        root_layout.addWidget(self._title_bar)

        # 2. Content area (horizontal: sidebar | dashboard).
        content = QHBoxLayout()
        content.setContentsMargins(8, 6, 8, 8)
        content.setSpacing(8)

        # --- Left sidebar ---
        sidebar = QVBoxLayout()
        sidebar.setSpacing(6)

        # AI orb.
        self._ai_orb = AIVisualizer(theme=self._theme)
        self._ai_orb.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sidebar.addWidget(self._ai_orb, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Microphone level.
        self._mic = MicrophoneLevel(theme=self._theme)
        self._mic.setFixedWidth(80)
        sidebar.addWidget(self._mic, alignment=Qt.AlignmentFlag.AlignHCenter)

        sidebar.addStretch()

        # Clock.
        self._clock = ClockWidget(theme=self._theme)
        self._clock.setFixedWidth(150)
        sidebar.addWidget(self._clock, alignment=Qt.AlignmentFlag.AlignHCenter)

        sidebar_widget = QWidget()
        sidebar_widget.setLayout(sidebar)
        sidebar_widget.setFixedWidth(170)
        content.addWidget(sidebar_widget)

        # --- Central dashboard grid ---
        self._panel_grid = PanelGrid(theme=self._theme, orientation="vertical")

        # System gauges row (horizontal sub-grid).
        gauges_h = PanelGrid(theme=self._theme, orientation="horizontal")
        gauges_h.setMinimumHeight(190)

        # Health (headline).
        self._health_gauge = CircularGauge("HEALTH", "", 100.0, 0, theme=self._theme)
        hp = DashboardPanel("health", "System Health", self._health_gauge, theme=self._theme)
        hp.set_pinned(True)
        gauges_h.add_panel(hp)

        # CPU.
        self._cpu_gauge = CircularGauge("CPU", "%", 100.0, 0, theme=self._theme)
        gauges_h.add_panel(DashboardPanel("cpu", "CPU Usage", self._cpu_gauge, theme=self._theme))

        # Memory.
        self._mem_gauge = CircularGauge("RAM", "%", 100.0, 0, theme=self._theme)
        gauges_h.add_panel(DashboardPanel("memory", "Memory", self._mem_gauge, theme=self._theme))

        # GPU.
        self._gpu_gauge = CircularGauge("GPU", "%", 100.0, 0, theme=self._theme)
        gauges_h.add_panel(DashboardPanel("gpu", "GPU", self._gpu_gauge, theme=self._theme))

        # Disk.
        self._disk_gauge = CircularGauge("DISK", "%", 100.0, 0, theme=self._theme)
        gauges_h.add_panel(DashboardPanel("disk", "Disk", self._disk_gauge, theme=self._theme))

        self._panel_grid.add_panel(DashboardPanel("_gauges_row", "", gauges_h, theme=self._theme))

        # Network panel.
        self._net_widget = NetworkStatusWidget(theme=self._theme)
        self._panel_grid.add_panel(DashboardPanel("network", "Network", self._net_widget, theme=self._theme))

        # Weather panel.
        self._weather_widget = WeatherWidget(theme=self._theme)
        self._panel_grid.add_panel(DashboardPanel("weather", "Weather", self._weather_widget, theme=self._theme))

        # Calendar panel.
        self._calendar = CalendarWidget(theme=self._theme)
        self._panel_grid.add_panel(DashboardPanel("calendar", "Calendar", self._calendar, theme=self._theme))

        # Make gauges row non-draggable and label-less for a clean look.
        gauges_panel = self._panel_grid.get_panel("_gauges_row")
        if gauges_panel:
            gauges_panel.set_pinned(True)
            gauges_panel.set_collapsed(False)

        content.addWidget(self._panel_grid, stretch=1)
        root_layout.addLayout(content)

        # 3. Status bar (simple QLabel at the bottom).
        self._status_bar = QLabel(f"  {APP_NAME} v{APP_VERSION}")
        self._status_bar.setObjectName("Muted")
        self._status_bar.setFixedHeight(22)
        self._status_bar.setFont(QFont("Segoe UI", 8))
        root_layout.addWidget(self._status_bar)

        # Background renderer.
        self._background = AnimatedBackground(self._theme)
        self._background.resize(_DEFAULT_W, _DEFAULT_H)

    # ------------------------------------------------------------------
    # Theme application
    # ------------------------------------------------------------------

    def _apply_theme(self, theme: Theme) -> None:
        """Re-apply stylesheet + theme to every child."""
        self._theme = theme
        self.setStyleSheet(build_stylesheet(theme))
        self._title_bar.apply_theme(theme)
        self._background.apply_theme(theme)
        self._panel_grid.apply_theme(theme)
        # Sidebar widgets.
        for w in (self._ai_orb, self._mic, self._clock):
            w.apply_theme(theme)
        self.update()

    # ------------------------------------------------------------------
    # EventBus wiring
    # ------------------------------------------------------------------

    def _wire_events(self) -> None:
        """Subscribe to config/theme change events for live restyling."""
        self._bus.subscribe(
            Topics.GUI_THEME_CHANGED,
            lambda e: self._on_theme_changed(e.payload),
        )
        # Toast manager.
        self._toasts = ToastManager(self._bus, self, self._theme)
        # Startup notification.
        QTimer.singleShot(800, lambda: self._bus.publish(
            Topics.GUI_NOTIFICATION,
            Notification(title="NEXUS Online", message="Systems initialised. Ready.", severity=Severity.INFO).as_event("GUI")
        ))

    def _on_theme_changed(self, theme_id: str) -> None:
        mode = theme_id if isinstance(theme_id, str) else "dark"
        accent = self._config.get("app.accent", "cyan")
        from ..gui.themes.theme import build_theme
        self._apply_theme(build_theme(mode, accent))
        self._toasts._theme = self._theme  # update toast theme

    # ------------------------------------------------------------------
    # System monitor event handlers
    # ------------------------------------------------------------------

    def _subscribe_system_events(self) -> None:
        """Wire monitor topics to gauge widgets."""
        self._bus.subscribe(Topics.SYSTEM_CPU, self._on_cpu)
        self._bus.subscribe(Topics.SYSTEM_MEMORY, self._on_memory)
        self._bus.subscribe(Topics.SYSTEM_GPU, self._on_gpu)
        self._bus.subscribe(Topics.SYSTEM_DISK, self._on_disk)
        self._bus.subscribe(Topics.SYSTEM_NETWORK, self._on_network)
        self._bus.subscribe(Topics.SYSTEM_HEALTH, self._on_health)
        self._bus.subscribe("weather.update", self._on_weather)
        # Brain / speech states.
        self._bus.subscribe(Topics.BRAIN_THINKING, self._on_brain_thinking)
        self._bus.subscribe(Topics.BRAIN_RESPONSE, self._on_brain_response)
        self._bus.subscribe(Topics.SPEECH_LISTENING, self._on_speech_listening)
        self._bus.subscribe(Topics.SPEECH_LEVEL, self._on_speech_level)

    def _on_cpu(self, event) -> None:
        s = event.payload
        self._cpu_gauge.set_value(s.percent, subtitle=f"{s.frequency_mhz:.0f} MHz")

    def _on_memory(self, event) -> None:
        s = event.payload
        self._mem_gauge.set_value(s.percent, subtitle=f"{s.used_gb:.1f} GB")

    def _on_gpu(self, event) -> None:
        s = event.payload
        if s.available:
            self._gpu_gauge.set_value(s.percent, subtitle=s.name)
        else:
            self._gpu_gauge.set_value(0, subtitle="N/A")

    def _on_disk(self, event) -> None:
        s = event.payload
        self._disk_gauge.set_value(s.percent, subtitle=f"{s.used_gb:.0f} GB")

    def _on_network(self, event) -> None:
        self._net_widget.set_sample(event.payload)
        online = event.payload.is_online
        self._status_bar.setText(
            f"  {APP_NAME} v{APP_VERSION}   ·   {'● Connected' if online else '○ Offline'}"
        )

    def _on_health(self, event) -> None:
        s = event.payload
        self._health_gauge.set_value(s.score, subtitle=s.status)

    def _on_weather(self, event) -> None:
        self._weather_widget.set_snapshot(event.payload)

    def _on_brain_thinking(self, event) -> None:
        self._ai_orb.set_state("thinking" if event.payload else "idle")

    def _on_brain_response(self, event) -> None:
        self._ai_orb.set_state("speaking")

    def _on_speech_listening(self, event) -> None:
        self._ai_orb.set_state("listening" if event.payload else "idle")
        self._mic.set_active(event.payload)

    def _on_speech_level(self, event) -> None:
        self._mic.set_level(event.payload)

    # ------------------------------------------------------------------
    # Background animation
    # ------------------------------------------------------------------

    def _advance_background(self) -> None:
        """Called every frame to advance the particle field."""
        import time
        now = time.time()
        dt = now - self._last_bg_time if self._last_bg_time else 0.033
        self._last_bg_time = now
        self._background.advance(dt)
        self.update()  # trigger paintEvent

    # ------------------------------------------------------------------
    # Paint the background behind everything
    # ------------------------------------------------------------------

    def paintEvent(self, _event) -> None:
        """Paint the animated particle field, then let Qt paint children."""
        # We intercept paintEvent to paint the background first, then the
        # default frame painting. The background fills the entire window.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg_color = QColor(self._theme.bg)
        painter.fillRect(self.rect(), bg_color)

        # Particle constellation on top of the flat bg.
        self._background.paint(painter)
        painter.end()

        # Let Qt continue with normal painting (children).
        super().paintEvent(_event)

    # ------------------------------------------------------------------
    # Resize handling
    # ------------------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        size = event.size()
        self._background.resize(size.width(), size.height())

    # ------------------------------------------------------------------
    # Settings dialog (stub — Module 1 has theme switching)
    # ------------------------------------------------------------------

    def _show_settings_dialog(self) -> None:
        from ..settings.settings_window import SettingsWindow
        dlg = SettingsWindow(self._config, self._bus, self._theme, self)
        dlg.theme_applied.connect(self._on_theme_changed)
        dlg.exec()


__all__ = ["MainWindow"]
