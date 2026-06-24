"""
NEXUS — Neural EXecutive Unified System.

A next-generation, modular desktop AI assistant.

The public package surface is intentionally small. Subsystems are imported
explicitly where needed:

    from nexus.core import EventBus, ConfigService, get_logger
    from nexus.gui import MainWindow

This file only exposes version metadata and lazy convenience imports so that
``import nexus`` stays cheap.
"""

from __future__ import annotations

__version__ = "0.1.0"
__author__ = "NEXUS Project"
__license__ = "MIT"

__all__ = ["__version__", "__author__", "__license__"]
