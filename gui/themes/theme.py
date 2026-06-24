"""
Theming system: colour palettes, theme definitions, and QSS generation.

The theme layer is deliberately decoupled from Qt widgets:

* :class:`Palette` holds raw colour values (hex strings) — pure data, unit
  testable, no Qt dependency.
* :class:`Theme` composes a palette with surface/opacity metadata for a given
  *mode* (dark / light / ultra).
* :func:`build_stylesheet` renders a complete Qt stylesheet (QSS) from a
  :class:`Theme`, so the GUI never hard-codes colours.

Live theme switching is orchestrated by :class:`ThemeManager`, which listens to
config-change events and re-publishes a ``gui.theme_changed`` event carrying
the new theme id. Widgets subscribe and re-style themselves.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from PySide6.QtGui import QColor

from ...core.events import Event, EventBus
from ...core.logging_setup import get_logger

_LOG = get_logger("Theme")


# ---------------------------------------------------------------------------
# Palette — named accent colours. Shared across all three modes.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Palette:
    """A named accent palette. All values are 6-digit hex colours."""

    name: str
    primary: str
    secondary: str
    accent: str
    glow: str        # lighter tint used for halos / glows
    success: str
    warning: str
    danger: str

    def lighten(self, hex_color: str, factor: float) -> str:
        """Mix *hex_color* toward white by *factor* (0..1). Returns hex."""
        c = QColor(hex_color)
        r, g, b, _ = c.getRgb()
        r = int(r + (255 - r) * factor)
        g = int(g + (255 - g) * factor)
        b = int(b + (255 - b) * factor)
        return f"#{r:02x}{g:02x}{b:02x}"

    def darken(self, hex_color: str, factor: float) -> str:
        """Mix *hex_color* toward black by *factor* (0..1). Returns hex."""
        c = QColor(hex_color)
        r, g, b, _ = c.getRgb()
        r = int(r * (1 - factor))
        g = int(g * (1 - factor))
        b = int(b * (1 - factor))
        return f"#{r:02x}{g:02x}{b:02x}"


# Canonical, distinctive accent palettes. Each is engineered for strong
# contrast in all three modes.
PALETTES: dict[str, Palette] = {
    "cyan": Palette("cyan", "#22d3ee", "#06b6d4", "#67e8f9",
                    "#a5f3fc", "#34d399", "#fbbf24", "#f87171"),
    "violet": Palette("violet", "#a78bfa", "#8b5cf6", "#c4b5fd",
                      "#ddd6fe", "#34d399", "#fbbf24", "#f87171"),
    "emerald": Palette("emerald", "#34d399", "#10b981", "#6ee7b7",
                       "#a7f3d0", "#34d399", "#fbbf24", "#f87171"),
    "amber": Palette("amber", "#fbbf24", "#f59e0b", "#fcd34d",
                     "#fef3c7", "#34d399", "#fbbf24", "#f87171"),
    "magenta": Palette("magenta", "#f472b6", "#ec4899", "#f9a8d4",
                       "#fbcfe8", "#34d399", "#fbbf24", "#f87171"),
}

DEFAULT_PALETTE = PALETTES["cyan"]


# ---------------------------------------------------------------------------
# Theme — a Palette rendered for a specific mode.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Theme:
    """A fully-resolved theme: palette + mode-specific surface colours."""

    id: str                      # "dark" | "light" | "ultra"
    palette: Palette
    bg: str                      # app background
    surface: str                 # panel background
    surface_alt: str             # secondary panel / hover
    border: str                  # hairline borders
    text: str                    # primary text
    text_muted: str              # secondary text
    text_on_accent: str          # text drawn over the accent colour
    glow_alpha: float = 0.55     # halo strength 0..1

    # --- convenience derived colours ---
    @property
    def primary(self) -> str:
        return self.palette.primary

    @property
    def accent(self) -> str:
        return self.palette.accent

    @property
    def success(self) -> str:
        return self.palette.success

    @property
    def warning(self) -> str:
        return self.palette.warning

    @property
    def danger(self) -> str:
        return self.palette.danger


def _dark(p: Palette) -> Theme:
    return Theme(
        id="dark", palette=p,
        bg="#0a0e1a", surface="#111827", surface_alt="#1f2937",
        border="#1f2a3c", text="#e5e7eb", text_muted="#94a3b8",
        text_on_accent="#061018", glow_alpha=0.6,
    )


def _light(p: Palette) -> Theme:
    return Theme(
        id="light", palette=p,
        bg="#f1f5f9", surface="#ffffff", surface_alt="#e2e8f0",
        border="#cbd5e1", text="#0f172a", text_muted="#475569",
        text_on_accent="#061018", glow_alpha=0.35,
    )


def _ultra(p: Palette) -> Theme:
    """High-contrast 'cinematic' dark mode with deeper blacks and hotter glow."""
    return Theme(
        id="ultra", palette=p,
        bg="#020409", surface="#0a0f1c", surface_alt="#121a2e",
        border="#1c2740", text="#f8fafc", text_muted="#7c8aa5",
        text_on_accent="#000000", glow_alpha=0.85,
    )


_BUILDERS = {"dark": _dark, "light": _light, "ultra": _ultra}
VALID_MODES: tuple[str, ...] = tuple(_BUILDERS.keys())


def build_theme(mode: str, accent: str = "cyan") -> Theme:
    """Compose a :class:`Theme` from a *mode* and accent palette name."""
    if mode not in _BUILDERS:
        raise ValueError(f"Unknown theme mode {mode!r}; choose from {VALID_MODES}")
    palette = PALETTES.get(accent, DEFAULT_PALETTE)
    return _BUILDERS[mode](palette)


def available_palettes() -> Iterable[str]:
    return PALETTES.keys()


# ---------------------------------------------------------------------------
# QSS stylesheet generation
# ---------------------------------------------------------------------------

def build_stylesheet(theme: Theme) -> str:
    """Render a complete Qt stylesheet for *theme*.

    The stylesheet targets generic widget classes and object names (set via
    ``setObjectName``) so panels stay consistent without per-widget colour
    hardcoding. Colours are injected via unique placeholder tokens and plain
    ``str.replace`` — this deliberately avoids ``str.format`` because QSS makes
    heavy use of ``{}`` and would otherwise need pervasive escaping.
    """
    p = theme.palette
    # rgba glow string for box-shadows (Qt supports rgba in QSS).
    glow = f"rgba({QColor(p.primary).red()},{QColor(p.primary).green()}," \
           f"{QColor(p.primary).blue()},{theme.glow_alpha})"

    substitutions = {
        "__BG__": theme.bg,
        "__SURFACE__": theme.surface,
        "__SURFACE_ALT__": theme.surface_alt,
        "__BORDER__": theme.border,
        "__TEXT__": theme.text,
        "__TEXT_MUTED__": theme.text_muted,
        "__TEXT_ON_ACCENT__": theme.text_on_accent,
        "__PRIMARY__": p.primary,
        "__SECONDARY__": p.secondary,
        "__ACCENT__": p.accent,
        "__GLOW_RGBA__": glow,
        "__SUCCESS__": p.success,
        "__WARNING__": p.warning,
        "__DANGER__": p.danger,
    }
    qss = _QSS_TEMPLATE
    for token, value in substitutions.items():
        qss = qss.replace(token, value)
    return qss


_QSS_TEMPLATE = """\
/* ===== NEXUS global stylesheet ===== */
QWidget {
    background-color: __BG__;
    color: __TEXT__;
    font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
}

/* --- Panels / cards --- */
QFrame#Panel, QFrame#Card {
    background-color: __SURFACE__;
    border: 1px solid __BORDER__;
    border-radius: 14px;
}
QFrame#Panel:hover {
    border-color: __SECONDARY__;
}

QLabel#PanelTitle {
    color: __TEXT__;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 2px;
}
QLabel#PanelValue {
    color: __ACCENT__;
    font-size: 26px;
    font-weight: 700;
}
QLabel#Muted { color: __TEXT_MUTED__; font-size: 11px; }

/* --- Buttons --- */
QPushButton {
    background-color: __SURFACE_ALT__;
    border: 1px solid __BORDER__;
    border-radius: 8px;
    padding: 6px 14px;
    color: __TEXT__;
}
QPushButton:hover {
    border-color: __PRIMARY__;
    color: __ACCENT__;
}
QPushButton:pressed { background-color: __SECONDARY__; }
QPushButton#Primary {
    background-color: __PRIMARY__;
    color: __TEXT_ON_ACCENT__;
    border: none;
    font-weight: 600;
}
QPushButton#Primary:hover { background-color: __ACCENT__; }

/* --- Window controls / title bar --- */
QFrame#TitleBar { background-color: __SURFACE__; border-bottom: 1px solid __BORDER__; }
QToolButton#WindowBtn {
    background: transparent;
    border: none;
    border-radius: 12px;
    padding: 4px;
    color: __TEXT_MUTED__;
}
QToolButton#WindowBtn:hover { background-color: __SURFACE_ALT__; color: __TEXT__; }
QToolButton#WindowBtn#closeBtn:hover { background-color: __DANGER__; color: white; }

/* --- Inputs --- */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox {
    background-color: __SURFACE__;
    border: 1px solid __BORDER__;
    border-radius: 8px;
    padding: 6px 8px;
    color: __TEXT__;
    selection-background-color: __PRIMARY__;
    selection-color: __TEXT_ON_ACCENT__;
}
QLineEdit:focus { border-color: __PRIMARY__; }

/* --- Scroll bars --- */
QScrollBar:vertical {
    background: transparent; width: 8px; margin: 2px;
}
QScrollBar::handle:vertical {
    background: __SURFACE_ALT__; border-radius: 4px; min-height: 24px;
}
QScrollBar::handle:vertical:hover { background: __SECONDARY__; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 2px; }
QScrollBar::handle:horizontal {
    background: __SURFACE_ALT__; border-radius: 4px; min-width: 24px;
}

/* --- Status / toast colours --- */
QFrame#Toast {
    background-color: __SURFACE__;
    border: 1px solid __BORDER__;
    border-radius: 10px;
}
QFrame#ToastSuccess { border-left: 4px solid __SUCCESS__; }
QFrame#ToastWarning { border-left: 4px solid __WARNING__; }
QFrame#ToastDanger  { border-left: 4px solid __DANGER__; }
QFrame#ToastInfo    { border-left: 4px solid __PRIMARY__; }
"""


# ---------------------------------------------------------------------------
# ThemeManager — bridges config events to live theme switching
# ---------------------------------------------------------------------------

class ThemeManager:
    """Owns the active theme and broadcasts changes on the EventBus.

    Subscribes to ``config.changed.app.theme`` and ``config.changed.app.accent``
    so changing either via the settings UI instantly restyles the whole app.
    """

    def __init__(self, event_bus: EventBus, mode: str = "dark", accent: str = "cyan") -> None:
        self._bus = event_bus
        self._theme = build_theme(mode, accent)
        self._bus.subscribe("config.changed.app.theme",
                            lambda e: self.apply(mode=e.payload))
        self._bus.subscribe("config.changed.app.accent",
                            lambda e: self.apply(accent=e.payload))

    @property
    def theme(self) -> Theme:
        return self._theme

    def apply(self, *, mode: str | None = None, accent: str | None = None) -> Theme:
        """Rebuild the theme and announce it. Returns the new theme."""
        new_mode = mode or self._theme.id
        new_accent = accent or self._theme.palette.name
        self._theme = build_theme(new_mode, new_accent)
        _LOG.info("Theme applied: mode={}, accent={}", new_mode, new_accent)
        self._bus.publish(
            Event(topic="gui.theme_changed", payload=self._theme.id, source="ThemeManager")
        )
        return self._theme


__all__ = [
    "Palette",
    "PALETTES",
    "DEFAULT_PALETTE",
    "Theme",
    "VALID_MODES",
    "build_theme",
    "available_palettes",
    "build_stylesheet",
    "ThemeManager",
]
