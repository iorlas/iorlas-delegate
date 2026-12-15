"""Bounded task display text; worker diagnostics belong only in terminal payloads."""

import re
import unicodedata

from .catalog import CATALOG
from .records import ActivitySummary, Session
from .registry import TERMINAL
from .stuck import is_stuck


def clean(text: str, limit: int) -> str:
    text = "".join(c for c in text if c.isspace() or not unicodedata.category(c).startswith("C"))
    return " ".join(text.split())[:limit]


def task_message(row: Session, summary: ActivitySummary, now: float) -> str:
    model = row.get("actual_model") or row["model"]
    model = next((alias for alias, pair in CATALOG.items() if pair == (row["harness"], model)), model)
    title = clean(row.get("title") or "", 48) or row["session_id"][:8]
    prefix = f"{title} · {clean(row.get('role') or '', 12)} · {clean(model, 24)}"
    state = row["state"]
    end = row.get("ended_at") or row["updated_at"] if state in TERMINAL else now
    elapsed = max(0, int(end - (row.get("started_at") or row["created_at"])))
    duration = f"{elapsed}s" if elapsed < 60 else f"{elapsed // 60}m"
    reason = row.get("reason") or ""
    queue = re.fullmatch(r"queued: provider .+ busy \((\d+) of (\d+)\)", reason)
    if state not in TERMINAL and (state == "queued" or queue):
        detail = "queued" + (f" · provider busy {queue[1]}/{queue[2]}" if queue else "")
    elif state in TERMINAL:
        detail = {"stopped": "cancelled", "interrupted": "failed"}.get(state, state)
        if detail == "failed":
            label = {
                "rate_limited": "rate limited",
                "credit_exhausted": "credit exhausted",
                "hung": "timed out",
                "read_only": "policy stop",
                "secrets": "policy stop",
                "policy": "policy stop",
            }.get((row.get("outcome") or {}).get("reason", ""), "worker error")
            detail += " · " + label
        detail += " · " + duration
    elif row.get("stop_requested"):
        detail = "stop requested · " + duration
    elif is_stuck(row, now):
        last = summary.get("last_activity_at") or row.get("started_at") or row["created_at"]
        detail = f"no activity {max(0, int(now - last)) // 60}m"
    elif row.get("phase") == "verifying" or state == "verifying":
        detail = "verifying · " + duration
    elif state == "running":
        detail = f"running · {summary.get('commands', {}).get('total', 0)} commands · {duration}"
    else:
        detail = ("launching" if state == "launching" else "unknown") + " · " + duration
    detail = detail[:64]
    return f"{prefix[: 117 - len(detail)]} · {detail}"
