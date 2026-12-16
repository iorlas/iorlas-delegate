"""Safe lane projections from the admission ledger; no credential resolution."""

from collections import Counter
from typing import cast

from . import lanes, ledger, routes
from .records import Record, Session
from .registry import Registry


def exhausted_until(rows: list[Session], lane: lanes.Lane, now: float) -> float | None:
    resets: list[float] = []
    for row in rows:
        if routes.exhaustion(row, lane, now, "") != "window_exhausted":
            continue
        evidence = (row["result"].get("outcome") or {}).get("evidence", {})
        for limit in cast(list[Record], evidence.get("rate_limits", [])):
            reset = limit.get("resets_at")
            if limit.get("exhausted") is True and isinstance(reset, (int, float)) and reset > now:
                resets.append(float(reset))
    return max(resets, default=None)


def transitions(rows: list[Session]) -> list[Record]:
    counts: Counter[tuple[str, str]] = Counter()
    for row in rows:
        evidence = (row["result"].get("outcome") or {}).get("evidence", {})
        reason = evidence.get("transition")
        if reason in ("spent_usd", "window_exhausted", "credit_exhausted"):
            counts[(row["identity"].get("route", ""), str(reason))] += 1
    return [{"route": route, "reason": reason, "count": count} for (route, reason), count in sorted(counts.items())]


def section(registry: Registry, since: float, now: float) -> Record:
    result: Record = {"lanes": [], "lanes_error": None}
    try:
        config = lanes.load()
    except ValueError:
        return {"lanes": [], "lanes_error": "Invalid lanes.json configuration."}
    if config is None:
        return result
    try:
        attempts, states = ledger.records(registry)
    except ValueError:
        return {"lanes": [], "lanes_error": "Lane accounting unreadable; reconcile persisted records."}
    rows: list[Record] = []
    pending = [row for row in states if row["liveness"].get("attempt_id") not in attempts]
    for name, lane in sorted(config.lanes.items()):
        history = [row for row in [*attempts.values(), *pending] if row["launch"].get("lane_name") == name]
        window = [row for row in history if since <= row["liveness"].get("admitted_at", row["liveness"]["created_at"]) <= now]
        if not window:
            continue
        spent, reserve, unknown = ledger.balance(attempts, states, lane, now)
        rows.append(
            {
                "name": name,
                "kind": lane.kind,
                "spent_usd": float(spent) if lane.kind == "api_key" else None,
                "reserve_usd": float(reserve),
                "budget_usd": float(lane.budget_usd) if lane.budget_usd is not None else None,
                "sessions": len({row["identity"]["session_id"] for row in window}),
                "unknown_costs": unknown,
                "exhausted_until": exhausted_until(history, lane, now),
                "transitions": transitions(window),
            }
        )
    result["lanes"] = rows
    return result
