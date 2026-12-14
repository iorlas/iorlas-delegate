"""Plan limits as harnesses last reported them; no network or credentials."""

import os

from .harnesses import ADAPTERS
from .records import Reading

DAYS = 3


def snapshot() -> dict[str, Reading]:
    found: dict[str, Reading] = {}
    for cli in dict.fromkeys(adapter.cli for adapter in ADAPTERS.values()):
        try:
            readings = cli(env=os.environ).quota(os.environ, DAYS)
        except OSError:
            continue
        for reading in readings:
            if reading.source not in found or reading.at > found[reading.source]["at"]:
                found[reading.source] = {
                    "at": reading.at,
                    "reached": reading.reached,
                    "windows": [{"label": w.label, "used": w.used_percent, "resets_at": w.resets_at} for w in reading.windows],
                }
    return found
