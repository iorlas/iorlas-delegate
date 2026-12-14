"""Owner-scoped, one-shot activity and completion notifications."""

import json
import math
import os
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from any_agent import Limits
from atomic_io import atomic_write_json
from process_lock import ProcessLock

from .evidence import failure_text
from .records import Session
from .registry import TERMINAL, Registry, owner_label

STUCK_AFTER = 600.0
HISTORY = 1800.0
CURSOR_CAP = 1024


def stuck(state: Session, activity_age: float, harness: str, *, threshold: float = STUCK_AFTER) -> bool:
    """Activity silence includes long tool calls; provider queue time never qualifies."""
    active = state["state"] in ("running", "launching", "verifying")
    queued = state["state"] == "launching" and (state.get("reason") or "").startswith("queued: provider ")
    kind = "opencode" if harness in ("deepseek", "grok", "zai") else harness
    limit = Limits.for_harness(kind)
    ceiling = limit.first_event_s if state["state"] == "launching" else limit.silence_s
    return active and not queued and activity_age >= min(threshold, ceiling * 0.9)


def activity_age(row: Session, now: float) -> float:
    baseline = row.get("started_at") or row["created_at"]
    with suppress(FileNotFoundError):
        baseline = max(baseline, (Path(row["session_dir"]) / "activity.jsonl").stat().st_mtime)
    return max(0, now - baseline)


def is_stuck(row: Session, now: float | None = None) -> bool:
    if row["state"] not in ("running", "launching", "verifying"):
        return False
    threshold = float(os.environ.get("DELEGATE_STUCK_AFTER_S", STUCK_AFTER))
    if not math.isfinite(threshold) or threshold <= 0:
        raise ValueError("DELEGATE_STUCK_AFTER_S must be finite and positive")
    return stuck(row, activity_age(row, time.time() if now is None else now), row["harness"], threshold=threshold)


def event_line(row: Session, state: str, now: float) -> str:
    session = row["session_id"][:8]
    if state == "stuck":
        age = activity_age(row, now)
        cause = f"no activity for {int(age // 60)} min" if age >= 60 else f"no activity for {age:.0f} s"
    else:
        cause = failure_text(row.get("outcome")) or row.get("answer_preview") or row.get("reason") or state
    cause = " ".join(cause.splitlines()[0].split())[:200]
    title = " ".join((row.get("title") or "untitled").split())[:80]
    hint = f"sessions {session}" + (f", stop {session}" if state == "stuck" else "")
    return f"{state} {session} {title} · {cause} · next: {hint}"


def owner_registry(owner: str | None) -> Registry:
    registry = Registry()
    if owner is None:
        return registry
    parents = {row["parent_id"] for row in registry.list_all() if owner in (row["parent_id"], row.get("owner"), owner_label(row))}
    if len(parents) > 1:
        raise ValueError("ambiguous owner label; use an owner id")
    return Registry(next(iter(parents), owner))


def claim(registry: Registry, rows: list[Session], began: float, now: float, quiet: set[str]) -> list[tuple[Session, str]]:
    """Serialize watchers; a bounded cursor advances its floor before forgetting event ids."""
    registry.safe(registry.base).mkdir(parents=True, exist_ok=True, mode=0o700)
    path = registry.safe(registry.base / "watch.json")
    with ProcessLock.acquire_exclusive(registry.safe(registry.base / "watch.lock"), timeout=5):
        saved = json.loads(path.read_text()) if path.exists() else {"since": began - HISTORY, "events": {}}
        floor = max(float(saved["since"]), began - HISTORY)
        events: dict[str, float] = saved["events"]
        found = []
        for row in rows:
            state = "stuck" if is_stuck(row, now) else row["state"]
            key = row["session_id"] + ":" + state
            ended = row.get("ended_at") or row.get("interrupted_at") or 0
            eligible = state == "stuck" and key not in quiet
            eligible |= state in TERMINAL and ended > floor and (ended >= began or not row["reported"])
            if eligible and key not in events:
                found.append((row, state))
                events[key] = now if state == "stuck" else ended
        ordered = sorted((at, key) for key, at in events.items() if at > floor)
        if len(ordered) > CURSOR_CAP:
            floor = max(floor, ordered[-CURSOR_CAP - 1][0])
        events = {key: at for at, key in ordered[-CURSOR_CAP:] if at > floor}
        atomic_write_json(path, {"since": floor, "events": events})
        return found


def watch(
    owner: str | None = None,
    timeout: float = 21600,
    *,
    clock: Callable[[], float] = time.time,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError("timeout must be finite and nonnegative")
    began, deadline = clock(), monotonic() + timeout
    registry = owner_registry(owner)
    rows = registry.list()
    quiet = {row["session_id"] + ":stuck" for row in rows if is_stuck(row, began)}
    while True:
        now = clock()
        found = claim(registry, rows, began, now, quiet)
        if found:
            print("; ".join(event_line(row, state, now) for row, state in found), flush=True)
            return int(any(state in ("failed", "stuck") for _, state in found))
        quiet.intersection_update(row["session_id"] + ":stuck" for row in rows if is_stuck(row, now))
        remaining = deadline - monotonic()
        if remaining <= 0:
            print("no events", flush=True)
            return 2
        sleep(min(1.0, remaining))
        rows = registry.list()
