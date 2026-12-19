"""Complete JSON object lines with physical line offsets; torn tails are retried."""

from __future__ import annotations

import json
from pathlib import Path

from .activity import redact_record
from .records import Record


def complete_records(path: Path, after: int = 0, *, tail_bytes: int | None = None) -> tuple[list[tuple[int, Record]], int]:
    try:
        with path.open("rb") as source:
            if tail_bytes is None:
                data = source.read()
            else:
                start = max(0, source.seek(0, 2) - tail_bytes)
                source.seek(start)
                data = source.read(tail_bytes)
                if start:
                    data = data.partition(b"\n")[2]
        lines = data.split(b"\n")
    except FileNotFoundError:
        return [], after
    found = []
    for offset, line in enumerate(lines[:-1]):
        if offset < after:
            continue
        try:
            item = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(item, dict):
            found.append((offset, redact_record(item)))
    return found, max(after, len(lines) - 1)
