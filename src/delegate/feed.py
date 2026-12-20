"""Read-only, all-owner pane projection; never expose worker bodies or bindings."""

import time
from pathlib import Path

from . import console, quota
from .evidence import verification_text
from .records import ActivitySummary, Record, Session, wire_session
from .registry import Registry, owner_label
from .stuck import is_stuck
from .task_status import clean, resumable
from .usage import cost

FIELDS = "session_id parent_id host state phase harness model actual_model requested created_at started_at ended_at updated_at"


def row(raw: Session, now: float) -> Record:
    flat = wire_session(raw)
    amount = cost(raw)
    state = flat.get("state")
    problems = raw["result"].get("problems", [])
    verification = verification_text(raw)
    active = state in {"launching", "queued", "running", "verifying"}
    failed = state in {"failed", "interrupted", "unknown"}
    issues = state == "done" and bool(problems or "rejected" in verification)
    live = raw["liveness"]
    activity = live_activity(raw) if state == "running" else {}
    stuck = is_stuck(raw, now)
    attention = stuck or failed or (state == "done" and "rejected" in verification)
    tokens = {key: raw["usage"].get("tokens", {}).get(key) for key in ("in", "cached", "out", "reasoning")}
    fresh = None if tokens["in"] is None else max(0, tokens["in"] - (tokens["cached"] or 0))
    return {
        **{key: clean(value, 160) if isinstance(value := flat.get(key), str) else value for key in FIELDS.split()},
        "owner_label": clean(owner_label(raw), 80),
        "section": "NEEDS ATTENTION" if attention else "ACTIVE" if active else "RECENT",
        "failed": failed,
        "reason": clean(live.get("reason") or "", 160) if failed else "",
        "issues": issues,
        "title": clean(raw["identity"].get("title") or "", 160),
        "stop_requested": bool(raw["liveness"].get("stop_requested")),
        "delivered": bool(raw["liveness"].get("delivered")),
        "stuck": stuck,
        "attempts": len(raw["result"].get("attempts", [])),
        **activity,
        "resumable": resumable(raw),
        "tokens": {**tokens, "fresh": fresh, "new": None if fresh is None else fresh + (tokens["out"] or 0)},
        "usage_incomplete": raw["usage"].get("accounting", {}).get("usage_incomplete"),
        "cost_usd": float(amount) if amount is not None else None,
        "cost_source": "harness" if amount is not None else "unknown",
        "problems": [clean(problem, 240) for problem in problems[:5]],
        "verification_text": clean(verification, 240),
    }


def live_activity(raw: Session) -> Record:
    path = Path(raw["identity"]["session_dir"]) / "activity.jsonl"
    summary: ActivitySummary
    try:
        summary = console.activity_summary(path, console.stamp(path), tail_bytes=65536)
    except OSError:
        summary = {}
    current = summary.get("current")
    return {
        "last_activity_at": summary.get("last_activity_at") or raw["liveness"].get("started_at") or raw["liveness"].get("created_at"),
        "waiting_on": current["kind"] if current else None,
        "current_since": current["at"] or None if current else None,
        # Tool arguments can be worker prompts. Show only their name.
        "current": clean(current["text"] if current["kind"] == "command" else current["name"], 120) if current else None,
    }


def limits(now: float) -> list[Record]:
    found: list[Record] = []
    for source, reading in quota.snapshot().items():
        for window in reading["windows"]:
            # Floor projection assumes no use since the reading, evaluated at this snapshot.
            pace = quota.pace(window, now, now) if reading["at"] <= now else "unknown"
            found.append(
                {
                    "name": window["name"],
                    "used_pct": window["used"],
                    "window_minutes": window["window_minutes"],
                    "resets_at": window["resets_at"],
                    "source": source,
                    "at": reading["at"],
                    "pace": pace,
                    "projected_pct": quota.projected(window, now) if pace in {"healthy", "watch", "will-run-out"} else None,
                    "fresh": quota.fresh(window, reading["at"], now),
                    "age": max(0, now - reading["at"]),
                }
            )
    return found


def snapshot() -> Record:
    now = time.time()
    registry = Registry()
    records = sorted(registry.list_all(observe=True), key=lambda r: (-(r["liveness"].get("created_at") or 0), r["identity"]["session_id"]))
    rows = []
    for raw in records:
        try:
            rows.append(row(raw, now))
        except (ValueError, KeyError, TypeError, AttributeError):
            registry.corrupt[raw["identity"]["session_id"]] = "invalid_record"
    return {
        "type": "snapshot",
        "seq": 0,
        "now": now,
        "rows": rows,
        "limits": limits(now),
        "corrupt": [{"session_id": key, "error": "invalid_record"} for key in sorted(registry.corrupt)],
    }
