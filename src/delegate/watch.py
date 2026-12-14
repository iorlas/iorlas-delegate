"""Owner-scoped activity and completion notifications."""

import json
import math
import os
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from any_agent import Limits
from atomic_io import atomic_write_json
from process_lock import ProcessLock

from .evidence import failure_text
from .records import Session
from .registry import TERMINAL, Registry, owner_label
from .watch_state import command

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
    try:
        uuid.UUID(owner)
        return Registry(owner)
    except ValueError:
        pass
    if registry.safe(registry.root / "sessions" / owner).is_dir():
        return Registry(owner)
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
    timeout: float | None = None,
    *,
    follow: bool = False,
    heartbeat: float = 0,
    clock: Callable[[], float] = time.time,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    timeout = (1800 if follow else 21600) if timeout is None else timeout
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError("timeout must be finite and nonnegative")
    if not math.isfinite(heartbeat) or heartbeat < 0:
        raise ValueError("heartbeat must be finite and nonnegative")
    if heartbeat and not follow:
        raise ValueError("heartbeat requires --follow")
    interval = max(5, heartbeat) * 60 if heartbeat else math.inf
    began, deadline = clock(), monotonic() + timeout
    beat = monotonic() + interval
    registry = owner_registry(owner)
    with ProcessLock.acquire_exclusive(registry.safe(registry.base / "watch.armed.lock")):
        return poll(registry, began, deadline, beat, interval, follow, clock, monotonic, sleep)


def poll(
    registry: Registry,
    began: float,
    deadline: float,
    beat: float,
    interval: float,
    follow: bool,
    clock: Callable[[], float],
    monotonic: Callable[[], float],
    sleep: Callable[[float], None],
) -> int:
    rows = registry.list()
    quiet = {row["session_id"] + ":stuck" for row in rows if is_stuck(row, began)}
    watching: set[str] | None = None
    while True:
        now = clock()
        atomic_write_json(
            registry.safe(registry.base / "watch.armed.json"),
            {"pid": os.getpid(), "mode": "follow" if follow else "oneshot", "started_at": began, "polled_at": now},
        )
        active = [row for row in rows if row["state"] in ("running", "launching", "verifying")]
        ids = {row["session_id"] for row in active}
        if follow and ids and ids != watching:
            print(status_line(active), flush=True)
        watching = ids
        found = claim(registry, rows, began, now, quiet)
        if found:
            line = "; ".join(event_line(row, state, now) for row, state in found)
            print(line + ("" if follow else "; then re-run: " + command(registry)), flush=True)
            if not follow:
                return int(any(state in ("failed", "stuck") for _, state in found))
        if follow and not active:
            print("all quiet: no active sessions", flush=True)
            return 0
        quiet.intersection_update(row["session_id"] + ":stuck" for row in rows if is_stuck(row, now))
        remaining = deadline - monotonic()
        if remaining <= 0:
            print("watch ended: no more events (timeout)" if follow else "no events", flush=True)
            return 2
        if follow and monotonic() >= beat:
            oldest = int(max(activity_age(row, now) for row in active) // 60)
            print(f"still running: {len(active)}, oldest silent {oldest} min", flush=True)
            beat = monotonic() + interval
        sleep(min(1.0, remaining))
        rows = registry.list()


def status_line(rows: list[Session]) -> str:
    running = [row for row in rows if not (row.get("reason") or "").startswith("queued: provider ")]
    names = ", ".join(row["session_id"][:8] + " " + " ".join((row.get("title") or "untitled").split()) for row in running)
    prefix, suffix = f"watching: {len(running)} running (", f"), {len(rows) - len(running)} queued"
    room = 160 - len(prefix) - len(suffix)
    return prefix + (names if len(names) <= room else names[: room - 3] + "...") + suffix
