"""
NEXUS application entry point.

Run with::

    python -m nexus

This bootstraps the application core (logging, configuration, event bus) and
launches the Qt GUI on the main thread.
"""

from __future__ import annotations

import sys

from .app import run


def main() -> int:
    """Console-script entry point. Returns the process exit code."""
    return run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
