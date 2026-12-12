"""Swap onto newer code with the same lock; dependency changes need a reconnect, and failed swaps keep the old code."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from .server import Server

ROOT = Path(__file__).resolve().parents[2]
_failed: set[str] = set()
pending: set[str] = set()


def key(name: str) -> tuple[int, ...] | None:
    parts = name.split(".")
    return tuple(int(p) for p in parts) if parts and all(p.isdigit() for p in parts) else None


def version(root: Path = ROOT) -> tuple[int, ...]:
    """The code's version from its plugin.json; empty when unreadable."""
    try:
        return key(json.loads((root / ".claude-plugin" / "plugin.json").read_text())["version"]) or ()
    except (OSError, ValueError, KeyError, AttributeError):
        return ()


def newest(root: Path = ROOT) -> Path | None:
    """A sibling install (`.../delegate/<version>/`) newer than `root`, else None; a dev checkout has no siblings."""
    here = key(root.name)
    if here is None:
        return None
    found = [
        (k, d)
        for d in root.parent.iterdir()
        if (k := key(d.name)) and k > here and d.name not in _failed and (d / "src" / "delegate" / "server.py").is_file()
    ]
    return max(found)[1] if found else None


def fresh(server: Server) -> Server:
    """Return `server`, or a new one on newer code. Imports everything anew first; any failure restores the old modules."""
    target = newest()
    if target is None:
        return server
    try:
        compatible = (target / "uv.lock").read_bytes() == (ROOT / "uv.lock").read_bytes()
    except OSError:
        compatible = False
    if not compatible:
        pending.add(target.name)
        return server
    modules, path = dict(sys.modules), list(sys.path)
    old = str(ROOT)
    try:
        for name in [n for n, m in sys.modules.items() if str(getattr(m, "__file__", None) or "").startswith(old)]:
            del sys.modules[name]
        sys.path[:] = [p for p in sys.path if not p.startswith(old)]
        sys.path.insert(0, str(target / "src"))
        # The immutable plugin install exposes the same Server contract; its class is reimported with the package.
        server_type = cast("type[Server]", importlib.import_module("delegate.server").Server)
        return server_type()
    except Exception as exc:
        sys.modules.clear()
        sys.modules.update(modules)
        sys.path[:] = path
        _failed.add(target.name)
        print(f"delegate: upgrade to {target.name} failed, keeping {ROOT.name}: {exc!r}", file=sys.stderr)
        return server
