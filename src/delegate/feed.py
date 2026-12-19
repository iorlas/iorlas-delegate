"""Read-only, all-owner pane projection; never expose worker bodies or bindings."""

import time

from .evidence import verification_text
from .records import Record, Session, wire_session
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
    failed = state in {"failed", "interrupted", "stopped"}
    issues = state == "done" and bool(problems or "rejected" in verification)
    live = raw["liveness"]
    recent = now - (live.get("ended_at") or live.get("updated_at") or live.get("created_at") or 0) < 86400
    return {
        **{key: clean(value, 160) if isinstance(value := flat.get(key), str) else value for key in FIELDS.split()},
        "owner_label": clean(owner_label(raw), 80),
        "section": "ACTIVE" if active else "NEEDS ATTENTION" if (failed or issues) and recent else "RECENT",
        "failed": failed,
        "issues": issues,
        "title": clean(raw["identity"].get("title") or "", 160),
        "stop_requested": bool(raw["liveness"].get("stop_requested")),
        "delivered": bool(raw["liveness"].get("delivered")),
        "stuck": is_stuck(raw),
        "resumable": resumable(raw),
        "tokens": {key: raw["usage"].get("tokens", {}).get(key) for key in ("in", "cached", "out", "reasoning")},
        "usage_incomplete": raw["usage"].get("accounting", {}).get("usage_incomplete"),
        "cost_usd": float(amount) if amount is not None else None,
        "cost_source": "harness" if amount is not None else "unknown",
        "problems": [clean(problem, 240) for problem in problems[:5]],
        "verification_text": clean(verification, 240),
    }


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
        "corrupt": [{"session_id": key, "error": "invalid_record"} for key in sorted(registry.corrupt)],
    }
