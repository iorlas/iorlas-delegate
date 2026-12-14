"""Activity silence diagnostics for sessions and the console."""

import math
import os
import time
from contextlib import suppress
from pathlib import Path

from any_agent import Limits

from .records import Session

STUCK_AFTER = 600.0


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
