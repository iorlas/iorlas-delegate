"""JSON console data, independent of the static client and the MCP's seven-day history."""

import json
import math
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from statistics import median

from . import evidence, quota
from .registry import Record, Registry, owner_label

ACTIVE = {"running", "launching"}
DAY = 86400
FIELDS = (
    "session_id", "parent_id", "title", "state", "host", "harness", "model", "actual_model", "requested", "effort", "role",
    "created_at", "started_at", "ended_at",
)


def stamp(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size
    except FileNotFoundError:
        return 0, 0


def activity(path: Path, after: int = 0) -> tuple[list[Record], int]:
    """Offsets count physical, complete lines, including corrupt ones; a torn final line is retried next poll."""
    lines: list[bytes]
    try:
        lines = path.read_bytes().splitlines(keepends=True)
    except FileNotFoundError:
        lines = []
    found = []
    next_line = 0
    for n, line in enumerate(lines):
        if not line.endswith(b"\n"):
            break
        next_line = n + 1
        if n < after:
            continue
        try:
            item = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(item, dict) and item.get("k") in ("message", "command"):
            found.append(item | {"n": n})
    return found, max(after, next_line)


@lru_cache(maxsize=1024)
def activity_summary(path: Path, signature: tuple[int, int]) -> Record:
    """Only a compact summary is retained, keyed by activity mtime and size, rather than every session's full log."""
    items, _ = activity(path)
    finished = evidence.finished_commands(items)
    failed = [item for item in finished if evidence.command_result(item) not in evidence.OK | {None}]
    times = [number(item["at"]) + max(0, number(item.get("d"))) / 1000 for item in items if number(item.get("at"))]
    return {
        "commands": {"total": len(finished), "failed": len(failed)},
        "last_activity_at": max(times, default=None),
        "problems": evidence.problems(items),
        "reasons": {evidence.command_result(item) for item in finished},
    }


def number(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else 0.0


def timestamp(value: object) -> float:
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0
    return number(value)


@lru_cache(maxsize=512)
def rollout(path: Path, signature: tuple[int, int]) -> list[Record]:
    """Codex's per-turn last_token_usage, tolerating unrelated, corrupt and incomplete rollout events."""
    turns = []
    try:
        with path.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    continue
                try:
                    event = json.loads(line)
                    payload = event["payload"]
                    usage = payload["info"]["last_token_usage"]
                    at = timestamp(event.get("timestamp"))
                    if payload.get("type") != "token_count" or not isinstance(usage, dict) or not at:
                        continue
                    turns.append({"at": at, "in": usage.get("input_tokens"), "cached": usage.get("cached_input_tokens"),
                                  "out": usage.get("output_tokens")})
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except FileNotFoundError:
        pass
    return turns


def turns(row: Record) -> list[Record]:
    path = row.get("transcript", {}).get("path")
    if row.get("harness") != "codex" or not path:
        return []
    try:
        return rollout(Path(path), stamp(Path(path)))
    except OSError:
        return []


def speed(rows: list[Record], now: float) -> list[Record]:
    samples: dict[tuple[str, str], list[float]] = defaultdict(list)
    seen = set()
    for row in rows:
        path = row.get("transcript", {}).get("path")
        if not path or path in seen:
            continue
        seen.add(path)  # resumed workers can refer to the same growing rollout
        series = turns(row)
        for previous, turn in pairwise(series):
            elapsed = turn["at"] - previous["at"]
            valid_output = isinstance(turn["out"], (int, float)) and math.isfinite(turn["out"]) and turn["out"] >= 0
            if now - 7 * DAY <= turn["at"] <= now and elapsed > 0 and valid_output:
                samples[(row.get("actual_model") or row.get("model") or "default", row["harness"])].append(turn["out"] / elapsed)
    return [{"model": model, "harness": harness, "tokens_per_s": median(values), "turns": len(values), "window_days": 7}
            for (model, harness), values in sorted(samples.items())]


class Data:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self.cached: list[Record] = []
        self.refreshed = float("-inf")
        self.mutex = threading.Lock()

    def sessions(self) -> list[Record]:
        """Overview and spend share one short-lived registry snapshot, including attempt usage."""
        with self.mutex:
            now = time.monotonic()
            if now - self.refreshed >= 1:
                self.cached = sorted(self.registry.list_all(), key=lambda row: row["created_at"], reverse=True)
                self.refreshed = now
            return self.cached

    def spend(self, days: int = 30) -> Record:
        now = time.time()
        days = max(1, min(30, days))
        today = datetime.fromtimestamp(now).date()
        since = today - timedelta(days=days - 1)
        groups: dict[tuple[str, ...], Record] = {}
        totals: Record = dict.fromkeys(("in", "cached", "out", "sessions"), 0)
        for session in self.sessions():
            day = datetime.fromtimestamp(session["created_at"]).date()
            if not since <= day <= today or session["created_at"] > now:
                continue
            totals["sessions"] += 1
            seen = set()
            for attempt in session.get("attempts") or [session]:
                key = (day.isoformat(), session.get("role") or "unknown",
                       attempt.get("actual_model") or attempt.get("model") or "default",
                       attempt["harness"], owner_label(session))
                row = groups.setdefault(key, dict(zip(("day", "role", "model", "harness", "owner_label"), key, strict=True))
                                        | dict.fromkeys(("sessions", "in", "cached", "out"), 0))
                if key not in seen:
                    row["sessions"] += 1
                    seen.add(key)
                for field in ("in", "cached", "out"):
                    value = max(0, number((attempt.get("tokens") or {}).get(field)))
                    row[field] += value
                    totals[field] += value
        return {"now": now, "days": days, "rows": [groups[key] for key in sorted(groups)], "totals": totals}

    def file(self, row: Record, name: str) -> Path:
        return self.registry.safe(Path(row["session_dir"]) / name)

    def brief(self, row: Record, limit: int = 32000) -> str:
        try:
            with self.file(row, "brief.txt").open() as stream:
                return stream.read(limit)
        except FileNotFoundError:
            return ""

    def summary(self, row: Record) -> Record:
        path = self.file(row, "activity.jsonl")
        return activity_summary(path, stamp(path))

    def row(self, raw: Record) -> Record:
        summary = self.summary(raw)
        tokens = raw.get("tokens") or {}
        return {key: raw.get(key) for key in FIELDS} | {
            "owner_label": owner_label(raw), "title": raw.get("title") or self.brief(raw, 60),
            "stop_requested": bool(raw.get("stop_requested")),
            "last_activity_at": summary["last_activity_at"] or raw.get("started_at") or raw["created_at"],
            "tokens": {key: tokens.get(key) for key in ("in", "cached", "out")} if any(v is not None for v in tokens.values()) else None,
            "commands": summary["commands"],
            "problems": (([evidence.failure_text(raw["outcome"])] if raw.get("outcome") else [])
                         + (raw.get("problems") or summary["problems"]))[:5],
        }

    def overview(self) -> Record:
        now = time.time()
        raw = self.sessions()
        selected = [r for r in raw if r["state"] in ACTIVE or r["created_at"] >= now - 30 * DAY][:500]
        rows = [self.row(r) for r in selected]
        limits = quota.snapshot() or None
        return {"now": now, "root": str(self.registry.root), "quota": limits, "rows": rows,
                "speed": speed(raw, now), "issues": issues(rows, [self.summary(r) for r in selected], limits, now)}

    def session(self, session: str, after: int = 0) -> Record:
        scoped, directory = self.registry.locate(session)
        raw = scoped.status(directory.name)
        path = scoped.file(directory, "result.json")
        result = json.loads(path.read_text()) if path.exists() else {}
        items, next_line = activity(self.file(raw, "activity.jsonl"), after)
        return self.row(raw) | {
            "brief": self.brief(raw), "answer": result.get("summary", {}).get("text") or "",
            "activity": [activity_item(item) for item in items], "next": next_line,
            "capped": bool(result.get("activity_capped")), "transcript": raw["transcript"],
            "session_dir": raw["session_dir"], "turns": turns(raw), "attempts": raw["attempts"],
        }


def activity_item(raw: Record) -> Record:
    item = {key: raw[key] for key in ("k", "s", "t", "at", "d", "x", "id", "w", "n") if key in raw}
    reason = evidence.command_result(raw)
    if reason:
        item["reason"] = reason.replace(" ", "_")
    output = raw.get("out", raw.get("o"))
    if isinstance(output, str):
        item["o"] = output[-1500:]
    item["cut"] = bool(raw.get("out_cut", raw.get("cut"))) or (isinstance(output, str) and len(output) > 1500)
    return item


def issues(rows: list[Record], summaries: list[Record], limits: Record | None, now: float) -> list[Record]:
    found = []
    inputs: dict[str, list[float]] = defaultdict(list)
    owners: dict[str, list[Record]] = defaultdict(list)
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
            "denied": "denied" in summary["reasons"], "crashed": "crashed" in summary["reasons"],
            "expensive": incoming >= 1_000_000 and incoming > 3 * baseline,
        }
        labels = {"quiet": "No activity for 2 min", "failing": "At least 25% of commands failed", "denied": "Sandbox denial",
                  "crashed": "Command crashed", "expensive": f"{incoming / 1_000_000:.1f}M in, {multiple:.1f}x the {model} median"}
        found.extend({"session": row["session_id"], "kind": kind, "text": labels[kind]} for kind, match in checks.items() if match)
    for group in owners.values():
        if len(group) >= 10:
            newest = max(group, key=lambda row: row["created_at"])
            found.append({"session": newest["session_id"], "kind": "spawns", "text": "10 or more sessions from one owner in 10 min"})
    for window in (limits or {}).get("codex", {}).get("windows", []):
        if window["used"] >= 80:
            found.append({"session": "", "kind": "limit", "text": f"Codex {window['label']} limit {window['used']:g}% used"})
    return found
