"""Codex plan limits as Codex last reported them in its own session files; no network, no credentials."""

from __future__ import annotations

import json
import math
import os
from datetime import datetime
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


def reading(raw: bytes) -> Record | None:
    try:
        event = json.loads(raw)
        at = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")).timestamp()
        limits = event["payload"]["rate_limits"]
        found = windows(limits) if isinstance(limits, dict) else []
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None
    if not found or not math.isfinite(at):
        return None
    return {"windows": found, "at": at, "reached": limits.get("rate_limit_reached_type")}


def rollout_readings(path: Path) -> list[Record]:
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            start = max(0, stream.tell() - TAIL)
            stream.seek(start)
            if start:
                stream.readline()  # discard a possibly partial first line
            lines = stream.read().split(b"\n")[:-1]
    except OSError:
        return []
    return [item for raw in lines if b'"rate_limits"' in raw and (item := reading(raw))]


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
