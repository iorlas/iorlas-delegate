"""Read-only, all-owner pane projection; never expose worker bodies or bindings."""

import time
from collections import defaultdict
from pathlib import Path
from typing import cast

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
    failed = state in {"failed", "interrupted", "unknown"}
    issues = state == "done" and bool(problems or "rejected" in verification)
    live = raw["liveness"]
    activity = live_activity(raw) if state == "running" else {}
    stuck = is_stuck(raw, now)
    tokens = {key: raw["usage"].get("tokens", {}).get(key) for key in ("in", "cached", "out", "reasoning")}
    fresh = None if tokens["in"] is None else max(0, tokens["in"] - (tokens["cached"] or 0))
    return {
        **{key: clean(value, 160) if isinstance(value := flat.get(key), str) else value for key in FIELDS.split()},
        "owner_label": clean(owner_label(raw), 80),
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


def snapshot(since: float | None = None, ack: frozenset[str] = frozenset()) -> Record:
    now = time.time()
    registry = Registry()
    records = sorted(registry.list_all(observe=True), key=lambda r: (-(r["liveness"].get("created_at") or 0), r["identity"]["session_id"]))
    rows = []
    for raw in records:
        try:
            rows.append(row(raw, now))
        except (ValueError, KeyError, TypeError, AttributeError):
            registry.corrupt[raw["identity"]["session_id"]] = "invalid_record"
    return project(rows, limits(now), now, since, ack, sorted(registry.corrupt))


def project(
    records: list[Record],
    limits: list[Record],
    now: float,
    since: float | None = None,
    ack: frozenset[str] = frozenset(),
    corrupt: tuple[str, ...] | list[str] = (),
) -> Record:
    rows, windows = records, limits
    since = now - 86400 if since is None else since
    retries = defaultdict(list)
    for r in rows:
        r["alert"] = alert(r, now, ack)
        if r["title"] and 0 <= now - (cast(float | None, r["created_at"]) or 0) <= 21600:
            retries[(r["title"], r["parent_id"])].append(r)
    for group in retries.values():
        if len(group) >= 3:
            level = "problem" if len(group) >= 5 or sum(r["failed"] and not owner_stopped(r) for r in group) >= 2 else "watch"
            for r in group:
                if r["session_id"] not in ack and not owner_stopped(r) and signal(r)["level"] != "problem":
                    r["alert"] = {"level": level, "why": f"{len(group)} rounds in 6h"}
    for r in rows:
        r["section"] = (
            "Needs you"
            if signal(r)["level"] != "good"
            else "Working"
            if active(r)
            else "Since you left"
            if (cast(float | None, r["ended_at"] or r["updated_at"] or r["created_at"]) or 0) >= since
            else "Earlier"
        )
    sections = ["Needs you", "Working", "Since you left", "Earlier"]
    rows.sort(
        key=lambda r: (
            sections.index(cast(str, r["section"])),
            {"problem": 0, "watch": 1, "good": 2}[cast(str, signal(r)["level"])],
            -(cast(float | None, r["ended_at"] or r["created_at"]) or 0),
            r["session_id"],
        )
    )
    return {
        "type": "snapshot",
        "seq": 0,
        "now": now,
        "rows": rows,
        "limits": windows,
        "verdict": verdict(rows, windows, now, since, bool(corrupt)),
        "blind": {"level": "blind", "headline": "No fresh data · as of " + time.strftime("%H:%M", time.localtime(now)), "reasons": []},
        "expires_at": now + 15,
        "corrupt": [{"session_id": key, "error": "invalid_record"} for key in corrupt],
    }


def active(r: Record) -> bool:
    return r["state"] in {"running", "queued", "launching", "verifying"}


def owner_stopped(r: Record) -> bool:
    return r["state"] == "stopped" or bool(r.get("stop_requested"))


def duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 86400}d" if seconds >= 86400 else f"{seconds // 3600}h" if seconds >= 3600 else f"{seconds // 60}m"


def alert(r: Record, now: float, ack: frozenset[str]) -> dict[str, str | None]:
    signals: list[tuple[int, str | None]] = [(0, None)]
    if not owner_stopped(r):
        age = now - (cast(float | None, r["started_at"] or r["created_at"]) or now)
        quiet = now - (cast(float | None, r.get("last_activity_at") or r["started_at"] or r["created_at"]) or now)
        if active(r):
            if r["state"] == "queued":
                age = now - (cast(float | None, r["created_at"]) or now)
                signals.append((2 if age >= 1800 else 1 if age >= 600 else 0, f"queued {duration(age)}"))
            else:
                signals.append((2 if age >= 3600 else 1 if age >= 1800 else 0, f"running {duration(age)}"))
                signals.append((2 if r["stuck"] else 1 if quiet >= 180 else 0, f"quiet {duration(quiet)}"))
        if r["session_id"] not in ack:
            rejected = "rejected" in cast(str, r["verification_text"])
            if r["failed"] or rejected:
                elapsed = (
                    None if r["started_at"] is None or r["ended_at"] is None else cast(float, r["ended_at"]) - cast(float, r["started_at"])
                )
                short = r["state"] == "failed" and elapsed is not None and 0 <= elapsed < 30 and not any(cast(Record, r["tokens"]).values())
                signals.append(
                    (
                        1 if short and not rejected else 2,
                        "verification rejected" if rejected else "failed start" if short else cast(str, r.get("reason") or r["state"]),
                    )
                )
        if r["state"] == "done" and not r.get("delivered", True):
            signals.append((1, "result never collected"))
    severity, why = max(signals, key=lambda s: s[0])
    return {"level": ["good", "watch", "problem"][severity], "why": why if severity else None}


def verdict(rows: list[Record], windows: list[Record], now: float, since: float, corrupt: bool) -> Record:
    reasons: list[tuple[int, str, str | None]] = []
    for w in sorted(windows, key=lambda w: -cast(float, w["projected_pct"] or w["used_pct"])):
        projected = cast(float | None, w["projected_pct"])
        level = (
            2
            if w["pace"] == "exhausted now" or (projected is not None and projected > 100)
            else (1 if projected is not None and projected >= 80 else 0)
        )
        if level:
            text = cast(str, w["source"]).capitalize() + (
                " exhausted" if w["pace"] == "exhausted now" else " runs dry before reset" if level == 2 else " approaching limit"
            )
            reasons.append((level, text, None))
    failures = defaultdict(list)
    for r in rows:
        if r["failed"] and signal(r)["level"] != "good":
            failures[r["harness"]].append(r)
    grouped = set()
    for harness, failed in failures.items():
        if len(failed) >= 3:
            level = 2 if any(signal(r)["level"] == "problem" for r in failed) else 1
            total = sum(r["harness"] == harness for r in rows)
            reasons.append(
                (
                    level,
                    f"{str(harness or 'unknown').capitalize()}: {len(failed)} of {total} starts failed",
                    cast(str, failed[0]["session_id"]),
                )
            )
            grouped.update(r["session_id"] for r in failed)
    uncollected = [r for r in rows if r["state"] == "done" and not r.get("delivered", True) and not owner_stopped(r)]
    if uncollected:
        reasons.append((1, f"{len(uncollected)} results never collected", cast(str, uncollected[0]["session_id"])))
    grouped.update(r["session_id"] for r in uncollected if signal(r)["level"] == "watch")
    for r in rows:
        if signal(r)["level"] != "good" and r["session_id"] not in grouped:
            reasons.append(
                (
                    2 if signal(r)["level"] == "problem" else 1,
                    f"{r['title'] or str(r['session_id'])[:8]}: {signal(r)['why']}",
                    cast(str, r["session_id"]),
                )
            )
    reasons.sort(key=lambda reason: -reason[0])
    level, headline = headline_for(rows, reasons, now, since)
    if corrupt:
        level, headline = "blind", "No fresh data · as of " + time.strftime("%H:%M", time.localtime(now))
    return {"level": level, "headline": headline, "reasons": [{"text": text, "session_id": sid} for _, text, sid in reasons[:3]]}


def headline_for(rows: list[Record], reasons: list[tuple[int, str, str | None]], now: float, since: float) -> tuple[str, str]:
    running = [r for r in rows if active(r)]
    level = "problem" if any(reason[0] == 2 for reason in reasons) else "watch" if reasons else "working" if running else "clear"
    if reasons:
        stuck = sum(bool(r["stuck"]) for r in rows)
        headline = (f"{stuck} stuck · " if stuck else f"{len(running)} working · " if running else "") + reasons[0][1]
    elif running:
        longest = max(now - (cast(float | None, r["started_at"] or r["created_at"]) or now) for r in running)
        headline = f"{len(running)} working · all moving · longest {duration(longest)}"
    else:
        ended = max((cast(float | None, r["ended_at"] or r["created_at"]) or now for r in rows), default=now)
        count = sum((cast(float | None, r["created_at"]) or 0) >= since for r in rows)
        headline = f"Idle {duration(now - ended)} · {count} runs since you left · 0 failed"
    return level, headline


def signal(r: Record) -> dict[str, str | None]:
    return cast(dict[str, str | None], r["alert"])
