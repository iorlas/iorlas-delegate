"""Hook-owned refusal receipts, independent of harness output text."""

import json
import os
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from any_agent.activity import Activity

from .activity import redact


def launch_env(env: dict[str, str], path: Path, attempt: str) -> dict[str, str]:
    return dict(env, DELEGATE_POLICY_BLOCKS=str(path), DELEGATE_POLICY_ATTEMPT=attempt)


def record(raw: str, rule: str) -> None:
    path = os.environ.get("DELEGATE_POLICY_BLOCKS")
    if not path:
        return
    try:
        data = json.loads(raw)
        inputs = data.get("tool_input") or {}
        row = {
            "command": redact(str(inputs.get("command") or data.get("tool_name") or ""))[:120],
            "rule": rule[:40],
            "at": time.time(),
            "id": str(data.get("tool_use_id") or "")[:200],
            "attempt": os.environ.get("DELEGATE_POLICY_ATTEMPT", "")[:200],
        }
        line = (json.dumps(row, ensure_ascii=True) + "\n").encode()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.fchmod(fd, 0o600)
            if os.write(fd, line) != len(line):
                raise OSError("short refusal receipt write")
        finally:
            os.close(fd)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(f"policy refusal receipt failed: {type(exc).__name__}", file=sys.stderr)


def read(path: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    try:
        with path.open() as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and isinstance(row.get("command"), str) and isinstance(row.get("rule"), str):
                    rows.append(row)
    except FileNotFoundError:
        pass
    return rows


def matches(item: Activity, blocks: Sequence[Mapping[str, object]]) -> bool:
    """Only attempt-scoped tool ids prove identity; command heads are display data."""
    return any(block.get("attempt") and block.get("id") and item.id == f"{block['attempt']}:{block['id']}" for block in blocks)


def summary(blocks: Sequence[Mapping[str, object]]) -> list[str]:
    if not blocks:
        return []
    heads = list(dict.fromkeys(" ".join(str(row["command"]).split())[:24] for row in blocks))
    suffix = f" +{len(heads) - 3} more" if len(heads) > 3 else ""
    return [f"{len(blocks)} blocked by policy (" + ", ".join(heads[:3]) + suffix + ")"]
