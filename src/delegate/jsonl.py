"""Complete JSON object lines with physical line offsets; torn tails are retried."""

from __future__ import annotations

import json
from pathlib import Path

from .activity import redact_record
from .records import Record


def record(line: bytes) -> Record | None:
    try:
        item = json.loads(line)
        return redact_record(item) if isinstance(item, dict) else None
    except (ValueError, UnicodeError):
        return None


def reverse_records(path: Path, before: int | None = None) -> tuple[list[tuple[int, Record]], int]:
    """One bounded backward page; byte cursors survive appends and include corrupt/torn lines."""
    try:
        with path.open("rb") as source:
            end = source.seek(0, 2)
            end = min(end, max(0, before)) if before is not None else end
            window_start = start = max(0, end - 1048576)
            source.seek(start)
            data = source.read(end - start)
        if start:
            skipped, _, data = data.partition(b"\n")
            start += len(skipped) + 1
        found = []
        offset = start
        for line in data.split(b"\n")[:-1]:
            if (item := record(line)) is not None:
                found.append((offset, item))
            offset += len(line) + 1
        return list(reversed(found)), window_start
    except FileNotFoundError:
        return [], 0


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
        if (item := record(line)) is not None:
            found.append((offset, item))
    return found, max(after, len(lines) - 1)
