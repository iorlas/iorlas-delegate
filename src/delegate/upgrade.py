"""Installed plugin version shared by MCP and the console listener."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def version(root: Path = ROOT) -> tuple[int, ...]:
    """The code's version from its plugin.json; empty when unreadable."""
    try:
        parts = json.loads((root / ".claude-plugin" / "plugin.json").read_text())["version"].split(".")
        return tuple(int(p) for p in parts) if parts and all(p.isdigit() for p in parts) else ()
    except (OSError, ValueError, KeyError, AttributeError):
        return ()
