"""Custom-painted HUD widgets for the NEXUS desktop shell."""

from .base import HudWidget
from .circular_gauge import CircularGauge, GaugeColoring
from .ai_visualizer import AIVisualizer
from .microphone_level import MicrophoneLevel
from .clock_calendar import ClockWidget, CalendarWidget
from .weather_widget import WeatherWidget
from .notifications import Notification, Severity, ToastCard, ToastManager
from .animated_background import AnimatedBackground
from .network_status import NetworkStatusWidget

__all__ = [
    "HudWidget",
    "CircularGauge",
    "GaugeColoring",
    "AIVisualizer",
    "MicrophoneLevel",
    "ClockWidget",
    "CalendarWidget",
    "WeatherWidget",
    "Notification",
    "Severity",
    "ToastCard",
    "ToastManager",
    "AnimatedBackground",
    "NetworkStatusWidget",
]
