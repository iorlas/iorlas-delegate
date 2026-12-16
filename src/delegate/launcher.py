"""Read-time host conversation titles; native discovery belongs to shelf."""

import os
import time

from .hosts import conversation
from .records import Session

TTL = 30.0
_seen: dict[tuple[str, str], tuple[float, str | None]] = {}


def launcher_name(row: Session) -> str | None:
    key = (row["identity"].get("host", "").lower(), row["identity"].get("parent_id", ""))
    if (hit := _seen.get(key)) and time.monotonic() - hit[0] < TTL:
        return hit[1]
    try:
        host = conversation(os.environ, *key)
        title = host.title if host else None
    except (OSError, ValueError):
        title = None
    _seen[key] = (time.monotonic(), title)
    return title
