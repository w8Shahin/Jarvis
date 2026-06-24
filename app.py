"""
Application bootstrap.

This module is the single entry point that wires together the entire NEXUS
runtime: logging, configuration, event bus, theme, system monitors, API
providers, and the Qt GUI. It is intentionally procedural — there is exactly
one top-level ``run()`` call that returns the process exit code.
"""

from __future__ import annotations

import signal
import sys
import time

from PySide6.QtWidgets import QApplication

from .core.config import ConfigService, env_override
from .core.constants import LOG_DIR
from .core.events import EventBus
from .core.logging_setup import configure_logging, get_logger
from .gui.themes.theme import ThemeManager, build_theme
from .gui.main_window import MainWindow
from .api.http_client import HttpClient
from .api.geolocation import GeolocationProvider
from .api.weather import WeatherProvider
from .system.monitors import SystemMonitor
from .core.constants import Topics

_LOG = get_logger("App")


def _ensure_dirs() -> None:
    """Create runtime directories if they don't exist."""
    for d in (LOG_DIR,):
        d.mkdir(parents=True, exist_ok=True)


def run(argv: list[str] | None = None) -> int:
    """Bootstrap the NEXUS application. Returns the process exit code.

    This function:
    1. Configures logging.
    2. Loads and validates configuration.
    3. Creates the EventBus and ThemeManager.
    4. Starts background services (system monitors, API providers).
    5. Launches the Qt GUI and blocks until the window is closed.
    6. Tears down all services cleanly.
    """
    _ensure_dirs()

    log_level = "INFO"  # Will be overridden by config once loaded.
    configure_logging(level=log_level, console=True)

    _LOG.info("NEXUS v0.1.0 starting…")

    # --- Configuration ---
    bus = EventBus()
    config = ConfigService(event_bus=bus)
    env_override(config)
    # Re-configure logging with the user's level from config.
    configure_logging(level=config.get("logging.level", "INFO"), console=True)

    # --- Theme ---
    mode = config.get("app.theme", "dark")
    accent = config.get("app.accent", "cyan")
    theme = build_theme(mode, accent)
    theme_mgr = ThemeManager(bus, mode=mode, accent=accent)

    # --- Qt application ---
    # Must exist before any widget is created.
    app = QApplication(argv or sys.argv)
    app.setQuitOnLastWindowClosed(True)
    app.setApplicationName("NEXUS")

    # --- Background services ---

    # System monitors (CPU, RAM, GPU, Disk, Network).
    sysmon = SystemMonitor(
        bus,
        interval=config.get("system.poll_interval_sec", 1.5),
        report_gpu_unavailable=config.get("system.report_gpu_unavailable", True),
    )
    sysmon.start()

    # HTTP client + providers.
    http = HttpClient(
        timeout=config.get("network.timeout_sec", 8),
        retries=config.get("network.retries", 2),
        user_agent=config.get("network.user_agent", "NEXUS/0.1"),
        cache_ttl=3600,
    )
    geo = GeolocationProvider(http, bus)
    weather = WeatherProvider(
        http, geo, bus,
        units=config.get("weather.units", "metric"),
        latitude=config.get("weather.latitude"),
        longitude=config.get("weather.longitude"),
    )

    # Fetch weather in a background thread so the GUI isn't blocked.
    import threading
    def _initial_weather():
        try:
            weather.fetch()
        except Exception:  # noqa: BLE001 - non-fatal
            _LOG.warning("Initial weather fetch failed", exc_info=True)
    threading.Thread(target=_initial_weather, daemon=True, name="WeatherInit").start()

    # Schedule periodic weather refreshes.
    def _weather_loop():
        while not _shutdown.is_set():
            _shutdown.wait(config.get("network.timeout_sec", 8) * 60)
            if _shutdown.is_set():
                break
            try:
                weather.fetch()
            except Exception:  # noqa: BLE001
                _LOG.debug("Periodic weather refresh failed")

    _shutdown = threading.Event()
    threading.Thread(target=_weather_loop, daemon=True, name="WeatherPoll").start()

    # --- Main window ---
    window = MainWindow(config, bus, theme_mgr.theme)
    window.show()

    if config.get("app.start_minimized", False):
        window.showMinimized()

    _LOG.info("NEXUS ready (theme={}, accent={})", mode, accent)

    # --- Run Qt event loop ---
    exit_code = app.exec()

    # --- Shutdown ---
    _shutdown.set()
    sysmon.stop(timeout=3.0)
    http.close()

    _LOG.info("NEXUS exited (code={})", exit_code)
    return exit_code


__all__ = ["run"]
