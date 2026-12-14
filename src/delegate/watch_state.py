"""A kernel-held watch signal; metadata is informational, never liveness evidence."""

import json
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from process_lock import probe

from .records import Session
from .registry import Registry


@dataclass(frozen=True)
class Armed:
    mode: str = "unknown"
    pid: int | None = None
    started_at: float | None = None
    polled_at: float | None = None


def armed(registry: Registry) -> Armed | None:
    if not probe(registry.safe(registry.base / "watch.armed.lock")).held:
        return None
    try:
        raw = json.loads(registry.safe(registry.base / "watch.armed.json").read_text())
        return Armed(**raw)
    except (OSError, ValueError, TypeError):
        return Armed()


def command(registry: Registry) -> str:
    return shlex.join([sys.executable, "-B", str(Path(__file__).with_name("server.py").resolve()), "watch", "--owner", registry.parent])


def active(registry: Registry, rows: list[Session] | None = None) -> list[Session]:
    return [
        row
        for row in (registry.list() if rows is None else rows)
        if row["parent_id"] == registry.parent and row["state"] in ("running", "launching", "verifying")
    ]


def block_reason(registry: Registry) -> str:
    rows = active(registry)
    if not rows or armed(registry):
        return ""
    names = ", ".join(row["session_id"][:8] + " " + " ".join((row.get("title") or "untitled").split())[:80] for row in rows[:5])
    return (
        f"{len(rows)} delegate sessions still running ({names}). No watch is armed, so nothing will wake you when they finish. "
        f"Before ending the turn start this in the background: {command(registry)} ; "
        f"or stop {rows[0]['session_id'][:8]} if you are abandoning the work."
    )


def warning(registry: Registry, rows: list[Session]) -> str:
    if state := armed(registry):
        return f"Watch: armed ({state.mode})"
    return f"WARNING: no watch armed, {len(active(registry, rows))} active: {command(registry)}"
