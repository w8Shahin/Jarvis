"""
Centralised logging configuration built on ``loguru``.

We expose two things:

* :func:`configure_logging` — wires up console + rotating file sinks, called
  once at application start.
* :func:`get_logger` — returns a bound logger with the given component name so
  every log line carries structured context about its origin.

Why loguru and not stdlib ``logging``? Loguru gives us rotation, retention,
async-safe sinks, structured binding and colourised output with drastically
less boilerplate, which matters in a twelve-module project. We keep a bridge
to stdlib (``InterceptHandler``) so third-party libraries that use
``logging.getLogger`` still flow through the same sinks.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

from loguru import logger as _logger

from .constants import APP_NAME, LOG_DIR

_CONFIGURED = False


class InterceptHandler(logging.Handler):
    """Forward stdlib :mod:`logging` records into loguru.

    Libraries like ``urllib3`` / ``requests`` log through stdlib; this handler
    makes sure their messages land in the same files as our own logs.
    """

    def emit(self, record: logging.LogRecord) -> None:  # pragma: no cover
        # Map stdlib level numbers to loguru level names.
        try:
            level: str | int = _logger.level(record.levelname).name
        except (ValueError, TypeError):
            level = record.levelno
        # Find the originating frame so loguru reports the real caller.
        frame, depth = logging.currentframe(), 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1
        _logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def configure_logging(
    *,
    level: str = "INFO",
    log_dir: Path | None = None,
    console: bool = True,
    rotation: str = "10 MB",
    retention: str = "14 days",
) -> None:
    """Install console + file sinks. Idempotent: safe to call more than once.

    Parameters
    ----------
    level:
        Minimum severity to emit (``DEBUG``, ``INFO``, ``WARNING`` ...).
    log_dir:
        Directory for rotating log files. Defaults to :data:`constants.LOG_DIR`.
    console:
        Whether to also log to ``stderr`` (colourised).
    rotation / retention:
        Loguru sink rotation and retention policies.
    """
    global _CONFIGURED
    if _CONFIGURED:
        return

    log_dir = Path(log_dir or LOG_DIR)
    log_dir.mkdir(parents=True, exist_ok=True)

    _logger.remove()  # drop loguru's default stderr sink
    _logger.configure(extra={"component": APP_NAME})

    if console:
        _logger.add(
            sys.stderr,
            level=level,
            colorize=True,
            backtrace=False,
            diagnose=False,
            format=(
                "<green>{time:HH:mm:ss}</green> | "
                "<level>{level: <8}</level> | "
                "<cyan>{extra[component]}</cyan> | "
                "{message}"
            ),
            enqueue=True,  # thread/process safe
        )

    _logger.add(
        log_dir / f"{APP_NAME.lower()}.log",
        level=level,
        rotation=rotation,
        retention=retention,
        compression="zip",
        encoding="utf-8",
        backtrace=True,
        diagnose=True,
        format=(
            "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | "
            "{extra[component]:<14} | {name}:{function}:{line} | {message}"
        ),
        enqueue=True,
    )

    # Bridge stdlib logging -> loguru so library logs are unified.
    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)

    _CONFIGURED = True


def get_logger(component: str, **bindings: Any):
    """Return a loguru logger bound to *component* plus optional structured fields.

    Usage::

        log = get_logger("SystemMonitor")
        log.info("polled sensors", cpu=42.0)
    """
    if not component:
        component = APP_NAME
    return _logger.bind(component=component, **bindings)


__all__ = ["configure_logging", "get_logger", "InterceptHandler"]
