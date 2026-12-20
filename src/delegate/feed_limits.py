"""Native pane windows merged with local quota observations."""

import math

from . import catalog, quota
from .records import Reading, Record


def supplied_limits(values: list[str], now: float) -> dict[str, Reading]:
    found: dict[str, Reading] = {}
    for value in values:
        source, kind, used, reset = value.split(":")
        minutes = catalog.SESSION_LIMITS.get(source, {}).get(kind)
        percent, epoch = float(used), float(reset)
        if minutes is None or not 0 <= percent <= 100 or not math.isfinite(epoch) or epoch <= now:
            raise ValueError("invalid pane limit")
        reading = found.setdefault(source, {"at": now, "reached": None, "windows": []})
        reading["windows"].append({"name": kind, "used": percent, "window_minutes": minutes, "resets_at": epoch})
    return found


def limits(now: float, supplied: list[str] | None = None) -> list[Record]:
    found: list[Record] = []
    for source, reading in (quota.snapshot() | supplied_limits(supplied or [], now)).items():
        for window in reading["windows"]:
            # Floor projection assumes no use since the reading, evaluated at this snapshot.
            pace = quota.pace(window, now, now) if reading["at"] <= now else "unknown"
            found.append(
                {
                    "name": window["name"],
                    "used_pct": window["used"],
                    "window_minutes": window["window_minutes"],
                    "resets_at": window["resets_at"],
                    "source": source,
                    "at": reading["at"],
                    "pace": pace,
                    "projected_pct": quota.projected(window, now) if pace in {"healthy", "watch", "will-run-out"} else None,
                    "fresh": quota.fresh(window, reading["at"], now),
                    "age": max(0, now - reading["at"]),
                }
            )
    return found
