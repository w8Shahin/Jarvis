"""
Domain-specific exception hierarchy.

A single hierarchy rooted at :class:`NexusError` lets callers catch "anything
NEXUS-related" without swallowing unrelated bugs, while still allowing fine
grained handling of individual failure modes.

Design rule: exceptions carry a human-readable ``message`` plus optional
machine-readable ``context`` dict for structured logging.
"""

from __future__ import annotations

from typing import Any


class NexusError(Exception):
    """Base class for every NEXUS-raised exception."""

    def __init__(self, message: str, *, context: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.context: dict[str, Any] = dict(context or {})

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

class ConfigError(NexusError):
    """Raised when configuration is missing, malformed, or fails validation."""


class ConfigNotFoundError(ConfigError):
    """The expected configuration file does not exist."""


# ---------------------------------------------------------------------------
# Core infrastructure
# ---------------------------------------------------------------------------

class EventBusError(NexusError):
    """Raised on misuse of the EventBus (e.g. publishing to an invalid topic)."""


# ---------------------------------------------------------------------------
# System / hardware
# ---------------------------------------------------------------------------

class MonitorError(NexusError):
    """A hardware monitor failed to read a sensor."""


class GPUNotAvailableError(MonitorError):
    """No supported GPU (e.g. no NVIDIA driver) is present.

    This is a *soft* error: callers are expected to degrade gracefully rather
    than crash, so monitors typically catch it and report ``None``.
    """


# ---------------------------------------------------------------------------
# External providers
# ---------------------------------------------------------------------------

class ProviderError(NexusError):
    """A remote provider (weather, geolocation, news, ...) failed."""


class ProviderUnavailableError(ProviderError):
    """The provider could not be reached (network / DNS / timeout)."""


class ProviderResponseError(ProviderError):
    """The provider responded but the payload was unusable."""


__all__ = [
    "NexusError",
    "ConfigError",
    "ConfigNotFoundError",
    "EventBusError",
    "MonitorError",
    "GPUNotAvailableError",
    "ProviderError",
    "ProviderUnavailableError",
    "ProviderResponseError",
]
