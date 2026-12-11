"""Codex plan limits as Codex last reported them in its own session files; no network, no credentials."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

Record = dict[str, Any]
TAIL = 262144
DAYS = 3


def label(minutes: int) -> str:
    return "weekly" if minutes >= 10080 else f"{minutes // 60} h" if minutes >= 60 else f"{minutes} min"


def windows(limits: Record) -> list[Record]:
    return [
        {"label": label(int(w["window_minutes"])), "used": float(w["used_percent"]), "resets_at": w.get("resets_at")}
        for w in (limits.get("primary"), limits.get("secondary"))
        if isinstance(w, dict) and "window_minutes" in w and "used_percent" in w
    ]


def codex() -> Record | None:
    """The newest `rate_limits` found in the latest Codex rollouts, with the time it was written."""
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    for day in sorted(root.glob("*/*/*"))[-DAYS:][::-1]:
        for path in sorted(day.glob("rollout-*.jsonl"))[::-1]:
            try:
                with path.open("rb") as stream:
                    stream.seek(0, 2)
                    size = stream.tell()
                    stream.seek(max(0, size - TAIL))
                    lines = stream.read().splitlines()
            except OSError:
                continue
            for raw in reversed(lines):
                if b'"rate_limits"' not in raw:
                    continue
                try:
                    event = json.loads(raw)
                    limits = event["payload"]["rate_limits"]
                    found = windows(limits) if isinstance(limits, dict) else []
                except (ValueError, KeyError, TypeError):
                    continue
                if found:
                    return {"windows": found, "at": path.stat().st_mtime, "reached": limits.get("rate_limit_reached_type")}
    return None


def snapshot() -> Record:
    found = codex()
    return {"codex": found} if found else {}
