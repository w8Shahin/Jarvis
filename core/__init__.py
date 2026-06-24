"""
NEXUS application core.

Re-exports the most commonly used primitives so callers can do::

    from nexus.core import EventBus, Event, ConfigService, get_logger

Submodules are always importable directly too (``from nexus.core.events import ...``).
"""

from __future__ import annotations

from .constants import Topics
from .events import Event, EventBus
from .exceptions import (
    NexusError,
    ConfigError,
    EventBusError,
    MonitorError,
    GPUNotAvailableError,
    ProviderError,
    ProviderUnavailableError,
    ProviderResponseError,
)
from .logging_setup import configure_logging, get_logger
from .config import ConfigService, RootConfig

__all__ = [
    "Topics",
    "Event",
    "EventBus",
    "ConfigService",
    "RootConfig",
    "configure_logging",
    "get_logger",
    "NexusError",
    "ConfigError",
    "EventBusError",
    "MonitorError",
    "GPUNotAvailableError",
    "ProviderError",
    "ProviderUnavailableError",
    "ProviderResponseError",
]
