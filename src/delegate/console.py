"""JSON console data, independent of the static client and the MCP's seven-day history."""

import json
import math
import threading
import time
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import cast

from any_agent import RolloutTurn
from any_agent.activity import decode

from . import console_lanes, evidence, feed, harnesses, machine_wire, quota, verification
from .activity import command_text
from .jsonl import complete_records
from .launcher import launcher_name
from .records import ActivitySummary, ConsoleRow, Counts, CurrentActivity, HistoryPage, Overview, Spend, SpendGroup, SpendRow, wire_session
from .registry import Record, Registry, Session, owner_label
from .task_status import output_tail
from .usage import token_counts, usage

ACTIVE = {"running", "launching", "queued", "verifying"}
DAY = 86400
FIELDS = [
    "session_id",
    "parent_id",
    "title",
    "state",
    "host",
    "harness",
    "model",
    "actual_model",
    "requested",
    "effort",
    "role",
    "created_at",
    "started_at",
    "ended_at",
    "harness_version",
    "sandbox",
    "harness_update",
]


def stamp(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size
    except FileNotFoundError:
        return 0, 0


def activity(
    path: Path, after: int = 0, *, tail_bytes: int | None = None, kinds: tuple[str, ...] = ("message", "command")
) -> tuple[list[Record], int]:
    """Offsets count physical, complete lines, including corrupt ones; a torn final line is retried next poll."""
    records, next_line = complete_records(path, after, tail_bytes=tail_bytes)
    return [item | {"n": item.get("n", n)} for n, item in records if item.get("k") in kinds], next_line


@lru_cache(maxsize=1024)
def activity_summary(path: Path, signature: tuple[int, int], *, tail_bytes: int | None = None) -> ActivitySummary:
    """Only a compact summary is retained, keyed by activity mtime and size, rather than every session's full log."""
    records, _ = complete_records(path, tail_bytes=tail_bytes)
    items = [item for _, item in records]
    latest = {item["id"]: item for item in items if item.get("k") in ("command", "tool") and item.get("id")}
    running = [item for item in latest.values() if item.get("s") == "running"]
    current = max(running, key=lambda item: number(item.get("at")), default=None)
    finished = evidence.finished_commands(items)
    failed = [item for item in finished if (meaning := item.exit_meaning) is not None and meaning.kind == "failed"]
    times = [number(item["at"]) + max(0, number(item.get("d"))) / 1000 for item in items if number(item.get("at"))]
    summary = ActivitySummary(
        {
            "output_tail": next((output_tail(str(item.get("t") or "")) for item in reversed(items) if item["k"] == "message"), []),
            "commands": {"total": len(finished), "failed": len(failed)},
            "last_activity_at": max(times, default=None),
            "problems": evidence.problems(items),
            "reasons": {item.reason for item in finished},
        }
    )
    if current:
        current = activity_item(current)
        summary["current"] = CurrentActivity(
            kind=str(current["k"]), name=str(current.get("n") or ""), text=str(current.get("t") or ""), at=number(current.get("at"))
        )
    return summary


def number(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else 0.0


@lru_cache(maxsize=1024)
def rollout(kind: str, path: Path, signature: tuple[int, int]) -> tuple[RolloutTurn, ...]:
    return harnesses.ADAPTERS[kind].make({}).turns(path)


def turns(row: Session) -> tuple[RolloutTurn, ...]:
    path = row["result"].get("transcript", {}).get("path")
    if row["launch"].get("harness") not in harnesses.ADAPTERS or not path:
        return ()
    try:
        return rollout(row["launch"]["harness"], Path(path), stamp(Path(path)))
    except OSError:
        return ()


def speed(rows: list[Session], now: float) -> list[Record]:
    samples: dict[tuple[str, str], list[float]] = defaultdict(list)
    seen = set()
    for row in rows:
        if (ended := row["liveness"].get("ended_at")) is not None and ended < now - 7 * DAY:
            continue
        path = row["result"].get("transcript", {}).get("path")
        if not path or path in seen:
            continue
        seen.add(path)  # resumed workers can refer to the same growing rollout
        for turn in turns(row):
            if now - 7 * DAY <= turn.at <= now and turn.duration and turn.usage.output is not None:
                model = turn.model or row["result"].get("actual_model") or row["launch"].get("model") or "default"
                samples[(model, row["launch"]["harness"])].append(turn.usage.output / turn.duration)
    return [
        {"model": model, "harness": harness, "tokens_per_s": median(values), "turns": len(values), "window_days": 7}
        for (model, harness), values in sorted(samples.items())
    ]


def attempt_counts(attempt: Session) -> Counts:
    used = usage(attempt)
    if not used:
        return {"in": None, "cached": None, "out": None, "reasoning": None, "usage_incomplete": True}
    return {
        "in": used.input,
        "cached": used.cached,
        "out": used.output,
        "reasoning": used.reasoning,
        "usage_incomplete": used.incomplete,
    }


def spend_counts(values: list[Counts]) -> Counts:
    """Sum observations for aggregation views without changing session/attempt null propagation."""
    result: Counts = {"in": None, "cached": None, "out": None, "reasoning": None, "usage_incomplete": None}
    for field in ("in", "cached", "out", "reasoning"):  # reasoning is summed when reported; absent never marks usage unknown
        known = [count for value in values if (count := value[field]) is not None]
        result[field] = sum(known) if known or not values else None
    missing = any(value[field] is None for value in values for field in ("in", "cached", "out"))
    markers = [value["usage_incomplete"] for value in values]
    result["usage_incomplete"] = True if missing or True in markers else None if None in markers else False
    return result


def spend_rows(groups: dict[tuple[str, ...], SpendGroup]) -> list[SpendRow]:
    rows: list[SpendRow] = []
    for key in sorted(groups):
        group = groups[key]
        counts = spend_counts(group["usages"])
        rows.append(
            {
                "day": group["day"],
                "role": group["role"],
                "model": group["model"],
                "harness": group["harness"],
                "owner_label": group["owner_label"],
                "parent_id": group["parent_id"],
                "sessions": group["sessions"],
                "unknown_sessions": len(group["unknown_sessions"]),
                "in": counts["in"],
                "cached": counts["cached"],
                "out": counts["out"],
                "reasoning": counts["reasoning"],
                "usage_incomplete": counts["usage_incomplete"],
            }
        )
    return rows


class Data:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self.cached: list[Session] = []
        self.refreshed = float("-inf")
        self.mutex = threading.Lock()

    def sessions(self) -> list[Session]:
        """History, spend and the idle loop share the existing full registry snapshot."""
        with self.mutex:
            now = time.monotonic()
            if now - self.refreshed >= 1:
                self.cached = sorted(self.registry.list_all(), key=lambda row: row["liveness"]["created_at"], reverse=True)
                self.refreshed = time.monotonic()
            return self.cached

    def spend(self, days: int = 30) -> Spend:
        now = time.time()
        days = max(1, min(30, days))
        today = datetime.fromtimestamp(now).date()
        since = today - timedelta(days=days - 1)
        groups: dict[tuple[str, ...], SpendGroup] = {}
        sessions = 0
        usages = []
        unknown_sessions = set()
        session_volumes = []
        names = {}
        ordered = sorted(self.sessions(), key=lambda r: (-r["liveness"]["created_at"], r["identity"].get("session_id", "")))
        for session in ordered:
            if session["identity"].get("owner", "").strip():
                names.setdefault(session["identity"].get("parent_id") or "unscoped", owner_label(session))
        for session in ordered:
            day = datetime.fromtimestamp(session["liveness"]["created_at"]).date()
            if not since <= day <= today or session["liveness"]["created_at"] > now:
                continue
            sessions += 1
            seen = set()
            session_values = []
            for attempt in session["result"].get("attempts") or [session]:
                key = (
                    day.isoformat(),
                    session["identity"].get("role") or "unknown",
                    attempt["result"].get("actual_model") or attempt["launch"].get("model") or "default",
                    attempt["launch"]["harness"],
                    session["identity"].get("parent_id") or "unscoped",
                )
                row = groups.setdefault(
                    key,
                    {
                        "day": key[0],
                        "role": key[1],
                        "model": key[2],
                        "harness": key[3],
                        "parent_id": key[4],
                        "owner_label": names.get(key[4], owner_label(session)),
                        "sessions": 0,
                        "usages": [],
                        "unknown_sessions": set(),
                    },
                )
                if key not in seen:
                    row["sessions"] += 1
                    seen.add(key)
                counts = attempt_counts(attempt)
                if any(counts[field] is None for field in ("in", "cached", "out")):
                    row["unknown_sessions"].add(sessions)
                    unknown_sessions.add(sessions)
                row["usages"].append(counts)
                usages.append(counts)
                session_values.append(counts)
            known = spend_counts(session_values)
            if known["in"] is not None or known["out"] is not None:
                session_volumes.append((known["in"] or 0) + (known["out"] or 0))
        total = spend_counts(usages)
        payload: Record = {
            "now": now,
            "days": days,
            "speed": speed(ordered, now),
            "calendar_days": [(since + timedelta(days=i)).isoformat() for i in range(days)],
            "period_start": datetime.combine(since, datetime.min.time()).timestamp(),
            **console_lanes.section(self.registry, datetime.combine(since, datetime.min.time()).timestamp(), now),
            "rows": spend_rows(groups),
            "totals": {
                **total,
                "sessions": sessions,
                "unknown_sessions": len(unknown_sessions),
                "top_session_tokens": sorted(session_volumes, reverse=True)[:3],
            },
        }
        return cast(Spend, payload)

    def file(self, row: Session, name: str) -> Path:
        return self.registry.safe(Path(row["identity"]["session_dir"]) / name)

    def brief(self, row: Session, limit: int = 32000) -> str:
        try:
            with self.file(row, "brief.txt").open() as stream:
                return stream.read(limit)
        except FileNotFoundError:
            return ""

    def summary(self, row: Session) -> ActivitySummary:
        path = self.file(row, "activity.jsonl")
        return activity_summary(path, stamp(path))

    def row(self, raw: Session) -> ConsoleRow:
        summary = self.summary(raw)
        flat = wire_session(raw)
        shared = feed.row(raw, time.time())
        tokens = raw["usage"].get("tokens") or {}
        shown = {k: tokens.get(k) for k in ("in", "cached", "out", "reasoning") if k != "reasoning" or "reasoning" in tokens}
        title = raw["identity"].get("title") or self.brief(raw, 60)
        if raw["liveness"].get("reason"):
            title = raw["liveness"]["reason"] + " · " + title
        return {
            **cast(ConsoleRow, {key: flat.get(key) for key in FIELDS}),
            **cast(ConsoleRow, {key: shared[key] for key in ("owner_label", "stop_requested", "stuck", "delivered")}),
            "verification": raw["result"].get("verification"),
            "verification_text": evidence.verification_text(raw),
            "owner": raw["identity"].get("owner") or None,
            "title": title,
            "answered": bool(raw["result"].get("answer_preview")),
            "last_activity_at": summary["last_activity_at"] or raw["liveness"].get("started_at") or raw["liveness"]["created_at"],
            "usage_incomplete": cast(bool | None, raw["usage"].get("accounting", {}).get("usage_incomplete")),
            "tokens": shown if any(v is not None for v in tokens.values()) else None,
            "commands": summary["commands"],
            "problems": (
                ([raw["liveness"]["reason"]] if raw["liveness"].get("reason") else [])
                + ([evidence.failure_text(raw["result"]["outcome"])] if raw["result"].get("outcome") else [])
                + (raw["result"].get("problems") or summary["problems"])
            )[:5],
        }

    def rows(self, raw: list[Session]) -> list[ConsoleRow]:
        launchers = {(r["identity"]["host"], r["identity"]["parent_id"]): r for r in raw}
        names = {key: launcher_name(row) for key, row in launchers.items()}
        return [ConsoleRow(self.row(r), launcher_name=names[(r["identity"]["host"], r["identity"]["parent_id"])]) for r in raw]

    def overview(self, *, bounded: bool = False) -> Overview:
        now = time.time()
        raw, omitted = self.registry.recent()
        selected = sorted(raw, key=lambda row: row["liveness"]["created_at"], reverse=True)
        if bounded:
            selected, extra = machine_wire.sample(selected)
            omitted += extra
        rows = self.rows(selected)
        limits = quota.snapshot() or None
        return {
            "now": now,
            "root": str(self.registry.root),
            "quota": limits,
            "rows": rows,
            "corrupt": self.registry.corrupt,
            "history_truncated": omitted > 0,
            "history_omitted": omitted,
            "issues": issues(rows, [self.summary(r) for r in selected], limits, now),
        }

    def history(self, offset: int = 0) -> HistoryPage:
        rows = [r for r in self.sessions() if r["liveness"]["state"] not in ACTIVE]
        page = rows[offset : offset + 50]
        visible = self.rows(page)
        return {
            "rows": visible,
            "next": offset + len(page),
            "remaining": max(0, len(rows) - offset - len(page)),
            "issues": issues(visible, [self.summary(r) for r in page], None, time.time()),
        }

    def session(self, session: str, after: int = 0) -> ConsoleRow:
        scoped, directory = self.registry.locate(session)
        raw = verification.current(scoped.status(directory.name))
        path = scoped.file(directory, "result.json")
        result = scoped.read(directory, "result.json")["result"] if path.exists() else {}
        items, next_line = activity(self.file(raw, "activity.jsonl"), after)
        payload: Record = {
            **self.rows([raw])[0],
            "lane_name": raw["launch"].get("lane_name"),
            "route": raw["identity"].get("route"),
            "host_session_id": raw["identity"].get("host_session_id"),
            "brief": self.brief(raw),
            "answer": result.get("summary", {}).get("text") or "",
            "activity": [activity_item(item) for item in items],
            "next": next_line,
            "capped": bool(result.get("activity_capped")),
            "transcript": raw["result"]["transcript"],
            "session_dir": raw["identity"]["session_dir"],
            "turns": [
                {"at": t.at, **token_counts(t.usage), "model": t.model, "duration": t.duration, "usage_incomplete": t.incomplete}
                for t in turns(raw)
            ],
            "attempts": [wire_session(a) for a in raw["result"]["attempts"]],
        }
        return cast(ConsoleRow, payload)


def activity_item(raw: Record) -> Record:
    item = {key: raw[key] for key in ("k", "s", "t", "at", "d", "x", "id", "w", "n") if key in raw}
    decoded = decode(json.dumps(raw))
    if decoded and (meaning := decoded.exit_meaning):
        item["reason"] = meaning.reason
        if meaning.module is not None:
            item["module"] = meaning.module
    if item.get("k") == "command" and isinstance(item.get("t"), str):
        item["t"] = command_text(cast(str, item["t"]))
    output = raw.get("out", raw.get("o"))
    if isinstance(output, str):
        item["o"] = output[-1500:]
    item["cut"] = bool(raw.get("out_cut", raw.get("cut"))) or (isinstance(output, str) and len(output) > 1500)
    return item


def issues(
    rows: Sequence[ConsoleRow], summaries: Sequence[ActivitySummary], limits: dict[str, quota.Reading] | None, now: float
) -> list[Record]:
    found: list[Record] = []
    inputs: dict[str, list[float]] = defaultdict(list)
    owners: dict[str, list[ConsoleRow]] = defaultdict(list)
    for row in rows:
        if row["tokens"] and row["tokens"].get("in") is not None:
            inputs[row.get("actual_model") or row["model"]].append(row["tokens"]["in"])
        if now - 600 <= row["created_at"] <= now:
            owners[row["parent_id"]].append(row)
    for row, summary in zip(rows, summaries, strict=True):
        commands = row["commands"]
        model = row.get("actual_model") or row["model"]
        incoming = (row["tokens"] or {}).get("in") or 0
        baseline = median(inputs[model]) if inputs[model] else 0
        multiple = incoming / baseline if baseline else float("inf")
        checks = {
            "quiet": row["state"] == "running" and now - row["last_activity_at"] >= 120,
            "failing": commands["total"] >= 4 and commands["failed"] / commands["total"] >= 0.25,
            "denied": "denied" in summary["reasons"],
            "crashed": "crashed" in summary["reasons"],
            "expensive": incoming >= 1_000_000 and incoming > 3 * baseline,
        }
        labels = {
            "quiet": "No activity for 2 min",
            "failing": "At least 25% of commands failed",
            "denied": "Sandbox denial",
            "crashed": "Command crashed",
            "expensive": f"{incoming / 1_000_000:.1f}M in, {multiple:.1f}x the {model} median",
        }
        found.extend({"session": row["session_id"], "kind": kind, "text": labels[kind]} for kind, match in checks.items() if match)
    for group in owners.values():
        if len(group) >= 10:
            newest = max(group, key=lambda row: row["created_at"])
            found.append({"session": newest["session_id"], "kind": "spawns", "text": "10 or more sessions from one owner in 10 min"})
    for source, reading in (limits or {}).items():
        for window in reading["windows"]:
            if (state := quota.pace(window, reading["at"], now)) in {"watch", "will-run-out", "exhausted now"}:
                found.append(
                    {"session": "", "kind": "limit", "text": f"{source.title()} {quota.label(window)} {state} · {window['used']:g}% used"}
                )
    return found
