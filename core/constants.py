"""
Application-wide constants.

Centralising magic values here keeps subsystems decoupled and makes tuning the
application a single-file affair. Nothing in this module imports third-party
code so it is safe to import from anywhere, including ``core.logging_setup``.
"""

from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------------------
# Filesystem layout
# ---------------------------------------------------------------------------

#: Root directory of the ``nexus`` package (this file's parent).
PACKAGE_ROOT: Path = Path(__file__).resolve().parent.parent

#: Directory for user-generated / runtime data (created on demand).
DATA_DIR: Path = PACKAGE_ROOT / "data"

#: Directory for cached downloads / API responses.
CACHE_DIR: Path = PACKAGE_ROOT / "cache"

#: Directory for rotating log files.
LOG_DIR: Path = PACKAGE_ROOT / "logs"

#: Default config baked into the distribution (read-only).
DEFAULTS_DIR: Path = PACKAGE_ROOT / "settings"

#: Bundled default YAML settings file.
DEFAULT_CONFIG_FILE: Path = DEFAULTS_DIR / "defaults.yaml"

#: User-overridable YAML settings file (created from defaults on first run).
USER_CONFIG_FILE: Path = DEFAULTS_DIR / "user_settings.yaml"

# ---------------------------------------------------------------------------
# Application identity
# ---------------------------------------------------------------------------

APP_NAME: str = "NEXUS"
APP_FULL_NAME: str = "Neural EXecutive Unified System"
APP_VERSION: str = "0.1.0"
APP_ORGANIZATION: str = "NEXUS Project"
APP_DOMAIN: str = "nexus.local"

# ---------------------------------------------------------------------------
# Event channel names (topics). Using string constants avoids typos and makes
# refactorings grep-able. See ``core.events.EventBus``.
# ---------------------------------------------------------------------------

class Topics:
    """Canonical event topic names used across all subsystems."""

    # System / telemetry -------------------------------------------------
    SYSTEM_CPU = "system.cpu"
    SYSTEM_MEMORY = "system.memory"
    SYSTEM_GPU = "system.gpu"
    SYSTEM_DISK = "system.disk"
    SYSTEM_NETWORK = "system.network"
    SYSTEM_HEALTH = "system.health"

    # Speech -------------------------------------------------------------
    SPEECH_WAKE_WORD = "speech.wake_word"
    SPEECH_LISTENING = "speech.listening"          # bool payload
    SPEECH_TRANSCRIPT = "speech.transcript"        # str payload
    SPEECH_LEVEL = "speech.level"                  # float 0..1 mic level

    # Brain / conversation ----------------------------------------------
    BRAIN_THINKING = "brain.thinking"              # bool payload
    BRAIN_RESPONSE = "brain.response"              # str payload
    BRAIN_EMOTION = "brain.emotion"                # str payload

    # GUI / shell --------------------------------------------------------
    GUI_THEME_CHANGED = "gui.theme_changed"        # theme id payload
    GUI_NOTIFICATION = "gui.notification"          # Notification payload
    GUI_COMMAND = "gui.command"                    # str payload (user input)

    # Lifecycle ----------------------------------------------------------
    APP_SHUTDOWN = "app.shutdown"


# ---------------------------------------------------------------------------
# Default timing / sizing knobs
# ---------------------------------------------------------------------------

#: How often (seconds) the system monitor thread polls hardware sensors.
SYSTEM_POLL_INTERVAL_SEC: float = 1.5

#: How often (seconds) the weather provider refreshes.
WEATHER_POLL_INTERVAL_SEC: float = 600.0  # 10 minutes

#: Default frame rate for animated HUD widgets.
HUD_ANIMATION_FPS: int = 30

__all__ = [
    "PACKAGE_ROOT",
    "DATA_DIR",
    "CACHE_DIR",
    "LOG_DIR",
    "DEFAULTS_DIR",
    "DEFAULT_CONFIG_FILE",
    "USER_CONFIG_FILE",
    "APP_NAME",
    "APP_FULL_NAME",
    "APP_VERSION",
    "APP_ORGANIZATION",
    "APP_DOMAIN",
    "Topics",
    "SYSTEM_POLL_INTERVAL_SEC",
    "WEATHER_POLL_INTERVAL_SEC",
    "HUD_ANIMATION_FPS",
]
