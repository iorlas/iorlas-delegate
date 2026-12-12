"""Codex plan limits as Codex last reported them in its own session files; no network, no credentials."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from any_agent import quota_windows

Record = dict[str, Any]
DAYS = 3


def label(minutes: int) -> str:
    return "weekly" if minutes >= 10080 else f"{minutes // 60} h" if minutes >= 60 else f"{minutes} min"


def rollout_readings(path: Path) -> list[Record]:
    try:
        return [{"at": reading.at, "reached": reading.reached,
                 "windows": [{"label": label(w.window_minutes), "used": w.used_percent, "resets_at": w.resets_at}
                             for w in reading.windows]} for reading in quota_windows(path)]
    except OSError:
        return []


def codex() -> Record | None:
    """Choose the newest valid event timestamp across the bounded rollout tails."""
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    readings = (
        item
        for day in sorted(root.glob("*/*/*"))[-DAYS:]
        for path in day.glob("rollout-*.jsonl")
        for item in rollout_readings(path)
    )
    return max(readings, key=lambda item: item["at"], default=None)


def snapshot() -> Record:
    found = codex()
    return {"codex": found} if found else {}
