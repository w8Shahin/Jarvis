"""
Layered, validated configuration system.

How it works
------------
1. :data:`constants.DEFAULT_CONFIG_FILE` (``settings/defaults.yaml``) ships with
   the app and is the source of truth for defaults.
2. :data:`constants.USER_CONFIG_FILE` (``settings/user_settings.yaml``) holds
   user overrides and is created from defaults on first run.
3. Both are deep-merged and validated by nested pydantic v2 models, so a
   malformed user file fails loudly at startup instead of silently misbehaving.

The :class:`ConfigService` is the single runtime handle. It is observable:
mutating a value via :meth:`set` re-validates, persists, and emits a
``config.changed.<section.key>`` event on the EventBus so widgets can refresh
live (this is how live theme switching works).
"""

from __future__ import annotations

import copy
import os
import threading
from pathlib import Path
from typing import Any, Iterator

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .constants import (
    APP_NAME,
    DEFAULT_CONFIG_FILE,
    USER_CONFIG_FILE,
)
from .events import EventBus, Event
from .exceptions import ConfigError
from .logging_setup import get_logger

_LOG = get_logger("Config")


# ---------------------------------------------------------------------------
# Pydantic models — one per YAML section. These guarantee type safety.
# ---------------------------------------------------------------------------

class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: str = "en"
    theme: str = "dark"
    accent: str = "cyan"
    start_minimized: bool = False
    always_on_top: bool = False
    frameless: bool = True

    @field_validator("theme")
    @classmethod
    def _valid_theme(cls, v: str) -> str:
        allowed = {"dark", "light", "ultra"}
        if v not in allowed:
            raise ValueError(f"app.theme must be one of {sorted(allowed)}")
        return v


class GuiConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    animation_fps: int = Field(default=30, ge=1, le=120)
    window_opacity: float = Field(default=0.96, ge=0.1, le=1.0)
    show_splash: bool = True
    remember_layout: bool = True


class SystemConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poll_interval_sec: float = Field(default=1.5, gt=0.1, le=60.0)
    report_gpu_unavailable: bool = True


class NetworkConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timeout_sec: float = Field(default=8.0, gt=0.5, le=120.0)
    retries: int = Field(default=2, ge=0, le=10)
    user_agent: str = "NEXUS/0.1"


class WeatherConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    units: str = "metric"
    auto_locate: bool = True
    latitude: float | None = None
    longitude: float | None = None

    @field_validator("units")
    @classmethod
    def _valid_units(cls, v: str) -> str:
        if v not in {"metric", "imperial"}:
            raise ValueError("weather.units must be 'metric' or 'imperial'")
        return v

    @field_validator("latitude")
    @classmethod
    def _valid_lat(cls, v: float | None) -> float | None:
        if v is None or -90.0 <= v <= 90.0:
            return v
        raise ValueError("weather.latitude must be in [-90, 90]")

    @field_validator("longitude")
    @classmethod
    def _valid_lon(cls, v: float | None) -> float | None:
        if v is None or -180.0 <= v <= 180.0:
            return v
        raise ValueError("weather.longitude must be in [-180, 180]")


class LoggingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: str = "INFO"
    retention: str = "14 days"

    @field_validator("level")
    @classmethod
    def _valid_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        up = v.upper()
        if up not in allowed:
            raise ValueError(f"logging.level must be one of {sorted(allowed)}")
        return up


class RootConfig(BaseModel):
    """Top-level validated configuration tree."""

    model_config = ConfigDict(extra="forbid")

    app: AppConfig = Field(default_factory=AppConfig)
    gui: GuiConfig = Field(default_factory=GuiConfig)
    system: SystemConfig = Field(default_factory=SystemConfig)
    network: NetworkConfig = Field(default_factory=NetworkConfig)
    weather: WeatherConfig = Field(default_factory=WeatherConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)


# ---------------------------------------------------------------------------
# YAML helpers
# ---------------------------------------------------------------------------

def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge *overlay* into a copy of *base*.

    Overlay wins for scalars; dicts are merged key-by-key; lists are replaced
    wholesale (we never partially merge lists).
    """
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if (
            key in result
            and isinstance(result[key], dict)
            and isinstance(value, dict)
        ):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _load_yaml(path: Path) -> dict[str, Any]:
    """Read a YAML file, returning ``{}`` if it is empty."""
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except FileNotFoundError:
        return {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Malformed YAML in {path}: {exc}") from exc
    return data or {}


# ---------------------------------------------------------------------------
# ConfigService — the runtime facade
# ---------------------------------------------------------------------------

class ConfigService:
    """Loads, validates, exposes, and persists application configuration.

    The service is intentionally synchronous: config reads happen on the hot
    path and must be cheap. Mutations are guarded by a lock so background
    threads can safely call :meth:`set`.
    """

    #: Topic prefix for live-change notifications: ``config.changed.<dotted>``.
    CHANGE_TOPIC_PREFIX = "config.changed"

    def __init__(
        self,
        *,
        defaults_file: Path | None = None,
        user_file: Path | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self._defaults_file = Path(defaults_file or DEFAULT_CONFIG_FILE)
        self._user_file = Path(user_file or USER_CONFIG_FILE)
        self._bus = event_bus
        self._lock = threading.RLock()
        self._config: RootConfig = self._load()

    # ------------------------------------------------------------------
    # Loading / persistence
    # ------------------------------------------------------------------

    def _load(self) -> RootConfig:
        """Merge defaults + user file, validate, and bootstrap user file."""
        if not self._defaults_file.exists():
            raise ConfigError(
                f"Default config not found: {self._defaults_file}",
                context={"path": str(self._defaults_file)},
            )

        merged = _load_yaml(self._defaults_file)

        # First-run bootstrap: copy defaults into the user file location so the
        # user has an obvious, documented place to put overrides.
        if not self._user_file.exists():
            try:
                self._user_file.parent.mkdir(parents=True, exist_ok=True)
                with self._user_file.open("w", encoding="utf-8") as fh:
                    fh.write(
                        "# NEXUS user configuration. Override any key from "
                        "defaults.yaml here.\n"
                        "# This file is created automatically on first run.\n\n"
                    )
                    yaml.safe_dump(merged, fh, sort_keys=False)
            except OSError as exc:
                # Non-fatal: we can still run on defaults alone.
                _LOG.warning("Could not create user config file: {}", exc)

        user_data = _load_yaml(self._user_file)
        if user_data:
            merged = _deep_merge(merged, user_data)

        try:
            cfg = RootConfig.model_validate(merged)
        except ValidationError as exc:
            raise ConfigError(
                f"Configuration validation failed:\n{exc}",
                context={"file": str(self._user_file)},
            ) from exc

        _LOG.info("Configuration loaded (theme={}, accent={})",
                  cfg.app.theme, cfg.app.accent)
        return cfg

    def reload(self) -> None:
        """Re-read both files and re-validate. Emits a generic change event."""
        with self._lock:
            self._config = self._load()
        if self._bus:
            self._bus.publish(Event(topic=f"{self.CHANGE_TOPIC_PREFIX}", source="Config"))

    def save(self) -> None:
        """Persist the *user-overridable* view back to ``user_settings.yaml``.

        Only keys that differ from defaults are written, to keep the user file
        small and meaningful. (We compare serialised forms to detect diffs.)
        """
        defaults = _load_yaml(self._defaults_file)
        current = self._config.model_dump()
        diff = self._diff(defaults, current)
        try:
            with self._user_file.open("w", encoding="utf-8") as fh:
                fh.write(
                    "# NEXUS user configuration. Only keys that differ from\n"
                    "# defaults.yaml are persisted. Edit freely.\n\n"
                )
                yaml.safe_dump(diff, fh, sort_keys=False)
        except OSError as exc:
            raise ConfigError(f"Cannot write user config: {exc}") from exc

    @staticmethod
    def _diff(base: dict[str, Any], head: dict[str, Any]) -> dict[str, Any]:
        """Return only the keys in *head* whose values differ from *base*."""
        out: dict[str, Any] = {}
        for key, value in head.items():
            base_val = base.get(key)
            if isinstance(value, dict) and isinstance(base_val, dict):
                sub = ConfigService._diff(base_val, value)
                if sub:
                    out[key] = sub
            elif value != base_val:
                out[key] = value
        return out

    # ------------------------------------------------------------------
    # Access
    # ------------------------------------------------------------------

    @property
    def root(self) -> RootConfig:
        """Direct access to the validated config tree (read-only contract)."""
        return self._config

    def get(self, dotted: str, default: Any = ... ) -> Any:
        """Fetch a value by dotted path, e.g. ``"app.theme"``.

        Raises ``KeyError`` if the path does not exist and *default* is not
        supplied; otherwise returns *default*.
        """
        obj: Any = self._config
        for part in dotted.split("."):
            if isinstance(obj, BaseModel):
                if part not in obj.__class__.model_fields:
                    if default is not ...:
                        return default
                    raise KeyError(dotted)
                obj = getattr(obj, part)
            elif isinstance(obj, dict):
                if part not in obj:
                    if default is not ...:
                        return default
                    raise KeyError(dotted)
                obj = obj[part]
            else:
                if default is not ...:
                    return default
                raise KeyError(dotted)
        return obj

    def set(self, dotted: str, value: Any) -> None:
        """Update a value by dotted path, re-validate, persist, and notify.

        Re-validation runs on the *whole* tree so cross-field invariants still
        hold. On validation failure the change is rejected and the in-memory
        config is untouched.
        """
        with self._lock:
            data = self._config.model_dump()
            node = data
            parts = dotted.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value

            try:
                new_root = RootConfig.model_validate(data)
            except ValidationError as exc:
                raise ConfigError(f"Invalid value for {dotted!r}: {exc}") from exc

            self._config = new_root
            self.save()

        if self._bus:
            self._bus.publish(
                Event(
                    topic=f"{self.CHANGE_TOPIC_PREFIX}.{dotted}",
                    payload=value,
                    source="Config",
                )
            )
        _LOG.debug("Config updated: {} = {!r}", dotted, value)

    # ------------------------------------------------------------------
    # Convenience
    # ------------------------------------------------------------------

    def iter_overrides(self) -> Iterator[tuple[str, Any]]:
        """Yield ``(dotted_path, value)`` for every key the user overrode."""
        defaults = _load_yaml(self._defaults_file)
        current = self._config.model_dump()

        def walk(prefix: str, base: dict, head: dict) -> Iterator[tuple[str, Any]]:
            for key, value in head.items():
                path = f"{prefix}.{key}" if prefix else key
                base_val = base.get(key, _MISSING)
                if isinstance(value, dict) and isinstance(base_val, dict):
                    yield from walk(path, base_val, value)
                elif base_val is _MISSING or value != base_val:
                    yield path, value

        yield from walk("", defaults, current)

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return f"<ConfigService theme={self._config.app.theme!r}>"


_MISSING: Any = object()


# ---------------------------------------------------------------------------
# Environment helpers
# ---------------------------------------------------------------------------

def env_override(config: ConfigService, prefix: str = "NEXUS_") -> ConfigService:
    """Apply ``NEXUS_<SECTION>_<KEY>`` environment overrides to *config*.

    Example: ``NEXUS_APP_THEME=ultra`` sets ``app.theme``. Only scalar values
    are supported (strings are coerced to bool/int/float where possible).
    Useful for containerised/portable deployments.
    """
    for env_key, raw in os.environ.items():
        if not env_key.startswith(prefix):
            continue
        remainder = env_key[len(prefix):].lower()
        # Map SECTION_KEY to section.key (first underscore splits section).
        if "_" not in remainder:
            continue
        section, *key_parts = remainder.split("_")
        dotted = f"{section}.{'_'.join(key_parts)}"
        try:
            current = config.get(dotted)
        except KeyError:
            continue
        config.set(dotted, _coerce(raw, type(current)))
    return config


def _coerce(raw: str, typ: type) -> Any:
    """Best-effort cast *raw* to *typ* (bool/int/float/str)."""
    if typ is bool:
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    try:
        return typ(raw)
    except (TypeError, ValueError):
        return raw


__all__ = [
    "AppConfig",
    "GuiConfig",
    "SystemConfig",
    "NetworkConfig",
    "WeatherConfig",
    "LoggingConfig",
    "RootConfig",
    "ConfigService",
    "env_override",
]
