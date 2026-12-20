"""Read-only, all-owner pane projection and bounded, redacted activity."""

import math
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import cast

from . import catalog, console, quota
from .evidence import verification_text
from .records import ActivitySummary, Reading, Record, Session, wire_session
from .registry import Registry, owner_label
from .spend import spend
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
    counts = raw["result"].get("summary", {}).get("res", {}).get("commands")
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
        **(
            {"commands": {k: counts[k] for k in ("total", "failed")}}
            if isinstance(counts, dict) and all(type(counts.get(k)) is int and cast(int, counts[k]) >= 0 for k in ("total", "failed"))
            else {}
        ),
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


def tail(session: str, n: int = 6) -> list[Record]:
    """Bounded console activity, including tools; malformed or unavailable logs are empty."""
    try:
        registry, directory = Registry().locate(session)
        items, _ = console.activity(
            registry.file(directory, "activity.jsonl"), tail_bytes=65536, kinds=("message", "command", "tool", "error")
        )
        latest: dict[object, Record] = {}
        for index, raw in enumerate(items):
            item = console.activity_item(raw)
            key = item.get("id") or index
            latest.pop(key, None)
            latest[key] = item
        final = next((item for item in reversed(items) if item.get("k") == "message"), None)
        done = registry.status(directory.name, observe=True)["liveness"]["state"] == "done"
        found: list[Record] = []
        for item in list(latest.values())[-max(1, n) :]:
            kind = str(item.get("k"))
            text = item.get("t") or (item.get("n") if kind == "tool" else "")
            if not isinstance(text, str) or not text:
                continue
            name = str(item.get("n") or "") + " " + text
            if kind == "error" or item.get("s") in {"failed", "error"} or item.get("x") not in (None, 0):
                kind = "error"
            elif kind == "message":
                kind = "final" if done and final and item.get("t") == final.get("t") and item.get("at") == final.get("at") else "message"
            else:
                patterns = {
                    "test": r"pytest|unittest|\btest\b|\bjust check\b",
                    "search": r"search|grep|\brg\b|glob",
                    "edit": r"edit|write|patch",
                    "read": r"read|\bcat\b|\bsed\b",
                }
                kind = next((k for k, pattern in patterns.items() if re.search(pattern, name, re.I)), "command")
            found.append({"at": console.number(item.get("at")), "kind": kind, "text": clean(text, 65536)})
        return found
    except Exception:
        return []


def supplied_limits(values: list[str], now: float) -> dict[str, Reading]:
    found: dict[str, Reading] = {}
    for value in values:
        source, kind, used, reset = value.split(":")
        minutes = catalog.SESSION_LIMITS.get(source, {}).get(kind)
        percent, epoch = float(used), float(reset)
        if minutes is None or not 0 <= percent <= 100 or not math.isfinite(epoch) or epoch <= now:
            raise ValueError("invalid pane limit")
        reading = found.setdefault(source, {"at": now, "reached": None, "windows": []})
        reading["windows"].append({"name": kind, "used": percent, "window_minutes": minutes, "resets_at": epoch})
    return found


def limits(now: float, supplied: list[str] | None = None) -> list[Record]:
    found: list[Record] = []
    for source, reading in (quota.snapshot() | supplied_limits(supplied or [], now)).items():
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


def snapshot(since: float | None = None, ack: frozenset[str] = frozenset(), supplied: list[str] | None = None) -> Record:
    now = time.time()
    registry = Registry()
    records = sorted(registry.list_all(observe=True), key=lambda r: (-(r["liveness"].get("created_at") or 0), r["identity"]["session_id"]))
    rows = []
    for raw in records:
        try:
            rows.append(row(raw, now))
        except (ValueError, KeyError, TypeError, AttributeError):
            registry.corrupt[raw["identity"]["session_id"]] = "invalid_record"
    return project(rows, limits(now, supplied), now, since, ack, sorted(registry.corrupt))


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
    titles = {r["session_id"]: r["title"] for r in rows if r["title"]}
    for r in rows:
        if r["parent_id"] in titles:
            r["owner_label"] = titles[r["parent_id"]]
        r["section"] = (
            "Needs you"
            if not owner_stopped(r)
            and (
                r["stuck"]
                or (
                    r["session_id"] not in ack
                    and (
                        r["failed"]
                        or "rejected" in cast(str, r["verification_text"])
                        or (r["state"] == "done" and not r.get("delivered", True))
                    )
                )
            )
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
    licences = capacity(rows, windows, now)
    spending = spend(rows, now)
    decision = verdict(rows, windows, now, since, bool(corrupt), licences, spending)
    return {
        "default_tab": "Needs you"
        if decision["level"] in {"problem", "watch"} and any(r["section"] == "Needs you" for r in rows)
        else "Live",
        "type": "snapshot",
        "seq": 0,
        "now": now,
        "rows": rows,
        "limits": windows,
        "licences": licences,
        "spend": spending,
        "activity": activity_strip(rows, now, since),
        "verdict": decision,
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
                short = failed_start(r)
                signals.append(
                    (
                        1 if short and not rejected else 2,
                        "verification rejected" if rejected else "failed start" if short else cast(str, r.get("reason") or r["state"]),
                    )
                )
        if r["state"] == "done" and not r.get("delivered", True) and r["session_id"] not in ack:
            signals.append((1, "result not read yet"))
    severity, why = max(signals, key=lambda s: s[0])
    return {"level": ["good", "watch", "problem"][severity], "why": why if severity else None}


def verdict(
    rows: list[Record], windows: list[Record], now: float, since: float, corrupt: bool, licences: list[Record], spending: Record
) -> Record:
    reasons: list[tuple[int, str, str | None]] = []
    for w in sorted(windows, key=lambda w: -cast(float, w["projected_pct"] or w["used_pct"])):
        level = window_level(w)
        if level:
            text = cast(str, w["source"]).capitalize() + (
                " exhausted" if w["pace"] == "exhausted now" else " runs dry before reset" if level == 2 else " approaching limit"
            )
            reasons.append((level, text, None))
    grouped = set()
    for licence in licences:
        streak = cast(int, licence["streak"])
        if streak:
            failed = sorted(
                [r for r in rows if source_of(r) == licence["source"] and failed_start(r) and not owner_stopped(r)],
                key=lambda r: -cast(float, r["created_at"] or 0),
            )[:streak]
            reasons.append((2 if streak >= 3 else 1, f"{licence['name']}: {streak} failed starts", cast(str, failed[0]["session_id"])))
            grouped.update(r["session_id"] for r in failed if signal(r)["level"] == "watch")
    uncollected = [r for r in rows if r["state"] == "done" and signal(r)["why"] == "result not read yet"]
    if uncollected:
        reasons.append((1, f"{len(uncollected)} finished results not read yet", cast(str, uncollected[0]["session_id"])))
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
    for lane in cast(list[Record], spending["harnesses"]):
        if lane["level"]:
            reasons.append((cast(int, lane["level"]), str(lane["reason"]), None))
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


def failed_start(r: Record) -> bool:
    start, end = cast(float | None, r["started_at"]), cast(float | None, r["ended_at"])
    return (
        r["state"] == "failed"
        and start is not None
        and end is not None
        and 0 <= end - start < 30
        and not any(cast(Record, r["tokens"]).values())
    )


def source_of(r: Record) -> str:
    return catalog.CAPACITY_SOURCES.get(str(r["harness"]), str(r["harness"]))


def window_level(w: Record) -> int:
    projected = cast(float, w["projected_pct"] or 0)
    return 2 if w["pace"] == "exhausted now" or projected > 100 else 1 if projected >= 80 else 0


def limit_duration(seconds: float) -> str:
    return f"{max(0, round(seconds / 3600))}h" if seconds >= 3600 else f"{max(0, int(seconds / 60))}m"


def window_text(w: Record, now: float) -> str:
    used, minutes = cast(float, w["used_pct"]), cast(float, w["window_minutes"])
    reset, projected = cast(float | None, w["resets_at"]), cast(float | None, w["projected_pct"])
    text = f"{'weekly' if minutes == 10080 else f'{minutes / 60:g}h'} {used:g}%"
    if projected is not None:
        text += f" → projected {projected:.0f}%"
    if reset is not None:
        text += f" · resets in {limit_duration(max(0, reset - now))}"
    return text + f" · read {limit_duration(cast(float, w['age']))} ago"


def capacity(rows: list[Record], windows: list[Record], now: float) -> list[Record]:
    found: list[Record] = []
    for source, name in catalog.CAPACITY_NAMES.items():
        readings = sorted(
            [w for w in windows if w["source"] == source], key=lambda w: (-window_level(w), -cast(float, w["projected_pct"] or 0))
        )
        recent = sorted(
            [r for r in rows if source_of(r) == source and 0 <= now - cast(float, r["created_at"] or 0) <= 604800],
            key=lambda r: -cast(float, r["created_at"] or 0),
        )
        if not readings and not recent:
            continue
        streak = 0
        for r in recent:
            if owner_stopped(r):
                continue
            if not failed_start(r):
                break
            streak += 1
        level = max(window_level(readings[0]) if readings else 0, 2 if streak >= 3 else 1 if streak else 0)
        stale = bool(readings and not readings[0]["fresh"])
        icon = "🔴" if level == 2 else "🟠" if level else "🟢" if readings else "○"
        number = f" ✕{streak}" if streak else f" {readings[0]['used_pct']:g}%" if readings else ""
        text = f"{icon} {name}{number}"
        detail = name + " " + (" · ".join(window_text(w, now) for w in readings) or "no reading")
        found.append(
            {
                "source": source,
                "name": name,
                "level": level,
                "streak": streak,
                "stale": stale,
                "text": text,
                "detail": detail,
                "title": detail,
                "hollow": not readings,
            }
        )
    return sorted(found, key=lambda p: (-cast(int, p["level"]), not p["level"] and not p["hollow"], p["source"]))


def activity_strip(rows: list[Record], now: float, since: float) -> Record:
    start = now - min(86400, max(21600, now - since))
    lanes: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        begin = cast(float | None, r["started_at"] or r["created_at"])
        end = now if active(r) else cast(float | None, r["ended_at"] or r["updated_at"] or begin)
        if begin is None or end is None or begin > now or end < start:
            continue
        source = source_of(r)
        lanes[source if source in catalog.PANE_LANES else "other"].append(str(r["session_id"]))
    return {
        "start": start,
        "end": now,
        "lanes": [
            {"harness": name, "session_ids": lanes[name], "text": f"{name.capitalize()} · {len(lanes[name])} runs"}
            for name in (*catalog.PANE_LANES, "other")
            if name in lanes
        ],
    }
