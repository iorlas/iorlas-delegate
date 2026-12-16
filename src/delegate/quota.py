"""Plan limits as harnesses last reported them; no network or credentials."""

import math
import os

from .harnesses import ADAPTERS
from .licenses import stripped
from .records import Reading, Window

DAYS = 3


def snapshot() -> dict[str, Reading]:
    found: dict[str, Reading] = {}
    env = stripped(os.environ)
    for adapter in ADAPTERS.values():
        try:
            readings = adapter.make(env).quota(env, DAYS)
        except OSError:
            continue
        for reading in readings:
            if reading.source not in found or reading.at > found[reading.source]["at"]:
                found[reading.source] = {
                    "at": reading.at,
                    "reached": reading.reached,
                    "windows": [
                        {"label": w.label, "used": w.used_percent, "resets_at": w.resets_at, "window_minutes": w.window_minutes}
                        for w in reading.windows
                    ],
                }
    return dict(sorted(found.items()))


def pace(window: Window, at: float, now: float) -> str:
    used, minutes, reset = window["used"], window["window_minutes"], window["resets_at"]
    if reset is None or not all(math.isfinite(v) for v in (used, minutes, reset, at, now)):
        return "unknown"
    elapsed = at - (reset - minutes * 60)
    if not 0 <= used <= 100 or minutes <= 0 or reset <= now or at > now or elapsed < 0:
        return "unknown"
    if now - at >= 300:
        return "stale"
    if used == 100:
        return "exhausted now"
    if elapsed < max(600, minutes * 3):
        return "gathering pace"
    projected = used / (elapsed / (minutes * 60))
    return "healthy" if projected < 80 else "watch" if projected <= 100 else "will-run-out"
