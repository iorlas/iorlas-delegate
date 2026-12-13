"""Complete JSON object lines with physical line offsets; torn tails are retried."""

from __future__ import annotations

import json
from pathlib import Path

from .activity import redact_record
from .records import Record


def complete_records(path: Path, after: int = 0) -> tuple[list[tuple[int, Record]], int]:
    try:
        lines = path.read_bytes().split(b"\n")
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
