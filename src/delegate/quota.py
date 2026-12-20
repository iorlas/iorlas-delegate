"""Plan limits as harnesses last reported them; no network or credentials."""

import math
import os

from any_agent.quota import QuotaWindow

from .harnesses import ADAPTERS
from .lanes import stripped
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
                        {
                            "name": w.name,
                            "used": w.used_percent,
                            "resets_at": w.resets_at,
                            "window_minutes": w.window_minutes,
                        }
                        for w in reading.windows
                    ],
                }
    return dict(sorted(found.items()))


def label(window: Window) -> str:
    return QuotaWindow(
        name=window["name"],
        used_percent=window["used"],
        window_minutes=int(window["window_minutes"]),
        resets_at=window["resets_at"],
    ).label


def projected(window: Window, at: float) -> float:
    minutes, reset = window["window_minutes"], window["resets_at"]
    if reset is None:
        raise ValueError("missing reset")
    return window["used"] / ((at - (reset - minutes * 60)) / (minutes * 60))


def fresh(window: Window, at: float, now: float) -> bool:
    return 0 <= now - at < min(60, max(5, window["window_minutes"] * 0.01)) * 60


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
    value = projected(window, at)
    return "healthy" if value < 80 else "watch" if value <= 100 else "will-run-out"
