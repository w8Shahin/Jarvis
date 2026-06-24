# NEXUS — Neural EXecutive Unified System

A next-generation desktop AI assistant inspired by futuristic cinematic assistants, built with a completely original implementation and UI.

> **Status:** Module 1 (Futuristic Desktop Interface) — in active development.
> Twelve modular subsystems planned. Each module is built and reviewed one at a time.

---

## Vision

NEXUS is an enterprise-grade, modular AI assistant that can control the user's computer, communicate naturally, automate workflows, and continuously improve. It is architected around **Clean Architecture**, **SOLID principles**, and an **event-driven core** so every subsystem is independently testable, replaceable, and extensible.

## Technology

| Concern         | Choice                          |
|-----------------|---------------------------------|
| Language        | Python 3.12+                    |
| UI Framework    | PySide6 (Qt6) — custom-painted HUD |
| System telemetry| `psutil`, `nvidia-ml-py`        |
| Config          | YAML + pydantic v2 validation   |
| Logging         | `loguru`                        |
| HTTP            | `requests`                      |
| Testing         | `pytest`, `pytest-qt`           |

## Module Roadmap

| #  | Module                       | Status        |
|----|------------------------------|---------------|
| 1  | Futuristic Desktop Interface | 🚧 In progress |
| 2  | Speech System                | ⏳ Planned     |
| 3  | AI Brain                     | ⏳ Planned     |
| 4  | Computer Control             | ⏳ Planned     |
| 5  | Vision                       | ⏳ Planned     |
| 6  | Automation                   | ⏳ Planned     |
| 7  | Internet Services            | ⏳ Planned     |
| 8  | Security                     | ⏳ Planned     |
| 9  | Memory                       | ⏳ Planned     |
| 10 | Plugins                      | ⏳ Planned     |
| 11 | Developer Mode               | ⏳ Planned     |
| 12 | Packaging & Distribution     | ⏳ Planned     |

## Architecture Overview

```
┌──────────────────────────────────────────────────────────┐
│                          GUI (Module 1)                  │
│   HUD widgets · Dashboard · Panels · Themes · Notifications │
└───────────────▲──────────────────────────┬──────────────┘
                │ Qt signals / commands    │ rendered state
┌───────────────┴──────────────────────────▼──────────────┐
│                        Application Core                 │
│  EventBus (pub/sub) · ConfigService · Logging · Theming │
└───▲───────▲───────▲───────▲───────▲───────▲───────▲─────┘
    │       │       │       │       │       │       │
  System   API    Memory   Brain  Speech  Vision  Plugins  ...
```

Every subsystem publishes/reads `Event` objects on a thread-safe `EventBus`. The GUI never calls subsystems directly — it reacts to events. This decoupling is what lets us add modules 2–12 without touching the shell.

## Quick Start

```bash
# From the nexus/ directory
pip install -r requirements.txt        # or: pip install -e ".[dev]"
python -m nexus                        # launch the desktop shell
```

## Project Layout

```
nexus/
├── core/            # Event bus, config, logging, theming, contracts
├── gui/             # HUD widgets, panels, themes, main window
├── system/          # CPU/RAM/GPU/disk/network monitors
├── api/             # External providers (weather, geolocation, ...)
├── settings/        # Default config + user overrides
├── logs/            # Rotating log output
├── tests/           # Unit + GUI tests
├── docs/            # Per-module documentation
└── pyproject.toml
```

## License

MIT
