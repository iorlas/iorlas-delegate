"""Native quota collection runs only in the explicit refresh command; snapshots read this safe cache."""

from __future__ import annotations

import json
import math
import os
import time
from typing import cast

from any_agent.quota import QuotaReading
from atomic_io import atomic_write_json
from process_lock import LockHeldError, ProcessLock

from .harnesses import ADAPTERS
from .lanes import stripped
from .records import Reading, Record, Window
from .registry import Registry

TTL = 300


def project(reading: QuotaReading) -> Reading:
    windows: list[Window] = []
    for window in reading.windows:
        windows.append(
            {
                "name": window.name,
                "used": window.used_percent,
                "resets_at": window.resets_at,
                "window_minutes": window.window_minutes,
            }
        )
    return {
        "at": reading.at,
        "reached": reading.reached,
        "windows": windows,
    }


def number(value: object) -> bool:
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def load() -> tuple[float, dict[str, Reading]]:
    """Return validated cache evidence; corrupt or absent cache is optional."""
    try:
        with (Registry().root / "quota-refresh.json").open("rb") as stream:
            raw = json.loads(stream.read(262144))
        if not isinstance(raw, dict):
            return 0, {}
        attempted = raw.get("attempted_at", 0)
        found: dict[str, Reading] = {}
        sources = {source for adapter in ADAPTERS.values() for source in adapter.quota_sources}
        for source, reading in raw.get("readings", {}).items():
            if source not in sources or not number(reading["at"]):
                continue
            windows: list[Window] = []
            for window in reading["windows"]:
                used, minutes, reset = window["used"], window["window_minutes"], window["resets_at"]
                if (
                    window["name"] in {"primary", "secondary"}
                    and number(used)
                    and used >= 0
                    and number(minutes)
                    and minutes > 0
                    and int(minutes) == minutes
                    and (reset is None or number(reset))
                ):
                    windows.append({"name": window["name"], "used": used, "window_minutes": minutes, "resets_at": reset})
            if windows:
                found[source] = {"at": reading["at"], "reached": None, "windows": windows}
        return float(attempted) if number(attempted) else 0, found
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return 0, {}


def refresh() -> str:
    """Attempt at most one native read per five minutes, including failed reads and competing processes."""
    readers = [reader for adapter in ADAPTERS.values() if (reader := adapter.quota_reader()) is not None]
    if not readers:
        return "fresh reader unavailable"
    root = Registry().root
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        lock = ProcessLock.acquire_exclusive(root / "quota-refresh.lock", timeout=0)
    except LockHeldError:
        return "refresh already running"
    with lock:
        attempted, readings = load()
        now = time.time()
        if 0 <= now - attempted < TTL and attempted:
            return "limits cached"
        path = root / "quota-refresh.json"
        # Persist the attempt before I/O so a failed or interrupted collector cannot cause a retry storm.
        atomic_write_json(path, {"attempted_at": now, "readings": readings})
        try:
            for reader in readers:
                for reading in reader(stripped(os.environ)):
                    readings[reading.source] = project(reading)
        except (OSError, ValueError, RuntimeError):
            return "fresh reading unavailable"
        atomic_write_json(path, cast("Record", {"attempted_at": now, "readings": readings}))
    return "limits refreshed"
