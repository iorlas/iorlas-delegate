"""Read Claude conversation names from a bounded transcript tail; never persist them on workers."""

import json
import re
from functools import lru_cache
from pathlib import Path

from .records import Session

UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
TAIL = 512 * 1024


@lru_cache(maxsize=512)
def title(path: Path, session: str, mtime: int, size: int, codex: bool = False) -> str | None:
    with path.open("rb") as stream:
        stream.seek(max(0, size - TAIL))
        if size > TAIL:
            stream.readline(TAIL)  # discard the partial first record
        lines = stream.read(TAIL).splitlines()
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(record, dict):
            continue
        if codex:
            name = record.get("thread_name") if record.get("id") == session else None
        else:
            name = record.get("customTitle") if record.get("type") == "custom-title" and record.get("sessionId") == session else None
        if isinstance(name, str) and name:
            return name
    return None


@lru_cache(maxsize=512)
def transcripts(root: Path, session: str) -> tuple[Path, ...]:
    paths = tuple(root.glob(f"*/{session}.jsonl"))
    if not paths:
        raise FileNotFoundError(session)  # misses stay uncached so new transcripts appear immediately
    return paths


def launcher_name(row: Session) -> str | None:
    session = row.get("parent_id", "")
    if not UUID.fullmatch(session):
        return None
    host = row.get("host", "").lower()
    root = Path.home() / ".claude" / "projects"
    try:
        if host == "codex":
            path = Path.home() / ".codex" / "session_index.jsonl"
            stat = path.stat()
            return title(path, session, stat.st_mtime_ns, stat.st_size, True)
        if host != "claude":
            return None
        for path in transcripts(root, session):
            resolved = path.resolve()
            if not resolved.is_relative_to(root.resolve()):
                continue
            try:
                stat = resolved.stat()
            except FileNotFoundError:
                transcripts.cache_clear()
                continue
            if name := title(resolved, session, stat.st_mtime_ns, stat.st_size):
                return name
    except OSError:
        pass
    return None
