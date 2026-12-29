"""Bounded, sanitized machine wire data and row validation."""

import json
import math
import re
from typing import cast

from .records import Record, Session
from .task_status import sanitized

BOUND = 2_000_000
ROW_LIMIT = 500
ACTIVE = {"running", "queued", "launching", "verifying"}
CONTROLS = dict.fromkeys(set(range(32)).difference({9, 10, 13}) | set(range(127, 160)))


def sanitize(value: object, depth: int = 0) -> object:
    if depth > 12:
        raise ValueError("machine data too deep")
    if isinstance(value, dict):
        if len(value) > 100:
            raise ValueError("machine object too large")
        return {str(sanitize(key, depth + 1)): sanitize(item, depth + 1) for key, item in value.items()}
    elif isinstance(value, list):
        if len(value) > 2000:
            raise ValueError("machine list too large")
        return [sanitize(item, depth + 1) for item in value]
    elif isinstance(value, str):
        if len(value) > 64000:
            raise ValueError("invalid machine text")
        return sanitized(value).translate(CONTROLS)
    elif value is not None and (
        type(value) not in {int, float, bool} or abs(cast(float, value)) > 1e15 or not math.isfinite(cast(float, value))
    ):
        raise ValueError("invalid machine value")
    return value


def field_valid(key: str, value: object) -> None:
    if key in {"tokens", "commands"}:
        if value is not None and (
            not isinstance(value, dict) or any(v is not None and (type(v) is not int or v < 0) for v in value.values())
        ):
            raise ValueError("invalid machine counts")
    elif key in {"problems"}:
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            raise ValueError("invalid machine problems")
    elif key.endswith("_at") or key in {"attempts", "cost_usd", "current_since"}:
        if value is not None and type(value) not in {int, float}:
            raise ValueError("invalid machine number")
    elif key in {"failed", "issues", "stop_requested", "delivered", "stuck", "resumable", "answered", "usage_incomplete"}:
        if value is not None and type(value) is not bool:
            raise ValueError("invalid machine flag")
    elif key == "harness_update" and value is not None:
        if not isinstance(value, dict) or any(not isinstance(v, (str, bool, type(None))) for v in value.values()):
            raise ValueError("invalid machine upgrade")
    elif key != "verification" and value is not None and not isinstance(value, str):
        raise ValueError("invalid machine field")


def rows_valid(rows: object) -> list[Record]:
    if not isinstance(rows, list):
        raise ValueError("expected machine rows")
    for row in rows:
        if not isinstance(row, dict) or not re.fullmatch(r"[0-9a-f]{32}", str(row.get("session_id", ""))):
            raise ValueError("invalid machine session")
        if not all(isinstance(row.get(k), str) for k in ("title", "state", "harness", "model", "owner_label")):
            raise ValueError("invalid machine labels")
        if row.get("parent_id") is not None and not isinstance(row["parent_id"], str):
            raise ValueError("invalid machine owner")
        if type(row.get("created_at")) not in {int, float}:
            raise ValueError("invalid creation time")
        for key, value in row.items():
            field_valid(key, value)
        if not {"title", "state", "parent_id", "host", "harness", "model", "created_at", "tokens", "problems"} <= row.keys():
            raise ValueError("incomplete machine row")
    return rows


def detail_items(value: object, texts: str, numbers: str, required: str) -> None:
    if not isinstance(value, list):
        raise ValueError("expected machine detail items")
    for item in value:
        if not isinstance(item, dict) or not set(required.split()) <= item.keys():
            raise ValueError("incomplete machine detail item")
        for key in texts.split():
            if (key in required.split() or item.get(key) is not None) and not isinstance(item.get(key), str):
                raise ValueError("invalid machine detail text")
        for key in numbers.split():
            if (key in required.split() or item.get(key) is not None) and type(item.get(key)) not in {int, float}:
                raise ValueError("invalid machine detail number")
        for key in ("tokens", "usage_incomplete"):
            if key in item:
                field_valid(key, item[key])


def session_valid(payload: Record) -> Record:
    extra = {"brief", "answer", "activity", "next", "capped", "transcript", "session_dir", "turns", "attempts", "launcher_name"}
    rows_valid([{k: v for k, v in payload.items() if k not in extra}])
    if not all(isinstance(payload.get(k), list) for k in ("activity", "turns", "attempts")):
        raise ValueError("invalid machine detail")
    if not all(isinstance(payload.get(k), str) for k in ("brief", "answer", "session_dir")):
        raise ValueError("invalid machine text")
    if not isinstance(payload.get("transcript"), dict) or type(payload.get("next")) is not int:
        raise ValueError("invalid machine detail cursor")
    detail_items(payload["activity"], "k s t id o reason", "n at d x w", "k t n at")
    detail_items(payload["turns"], "model", "at duration in cached out reasoning", "at")
    detail_items(payload["attempts"], "harness sandbox model state reason", "", "harness model state tokens")
    if any(not isinstance(a.get("tokens"), dict) for a in cast(list[Record], payload["attempts"])):
        raise ValueError("invalid attempt tokens")
    for key in ("path", "unavailable"):
        value = cast(Record, payload["transcript"]).get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError("invalid transcript text")
    return payload


def collect(payload: Record, view: str) -> tuple[list[Record], int, int]:
    source = payload.get("rows")
    if not isinstance(source, list):
        raise ValueError("expected machine rows")
    dropped, omitted = payload.get("dropped", 0), payload.get("omitted", 0)
    if type(dropped) is not int or type(omitted) is not int or min(dropped, omitted) < 0:
        raise ValueError("invalid machine row counts")
    rows = []
    for raw in source:
        try:
            value = sanitize(raw)
            if not isinstance(value, dict):
                raise ValueError("invalid machine row")
            row = {k: v for k, v in value.items() if k not in {"alert", "section"}}
            rows_valid([row])
            if view == "feed":
                required = {"started_at", "ended_at", "updated_at", "failed", "stuck", "verification_text"}
                if not required <= row.keys() or not isinstance(row["tokens"], dict) or not isinstance(row["verification_text"], str):
                    raise ValueError("incomplete feed row")
            elif not isinstance(row.get("commands"), dict):
                raise ValueError("missing command counts")
            rows.append(row)
        except (ValueError, TypeError, KeyError, RecursionError):
            dropped += 1
    return rows, dropped, omitted


def sample(records: list[Session]) -> tuple[list[Session], int]:
    ordered = sorted(records, key=lambda r: (r["liveness"]["state"] not in ACTIVE, -r["liveness"]["created_at"]))
    return ordered[:ROW_LIMIT], max(0, len(ordered) - ROW_LIMIT)


def priority(raw: object) -> tuple[bool, float]:
    if not isinstance(raw, dict):
        return True, 0
    created = raw.get("created_at")
    state = raw.get("state")
    active = isinstance(state, str) and state in ACTIVE
    if isinstance(created, (int, float)) and abs(created) <= 1e15:
        return not active, -float(created)
    return not active, 0


def export(payload: Record, view: str) -> Record:
    source = payload.get("rows")
    if not isinstance(source, list):
        raise ValueError("expected machine rows")
    ordered = sorted(source, key=priority)
    selected: list[Record] = []
    size = 1024  # envelope and separators, with room for counts
    dropped = cast(int, payload.get("dropped", 0))
    omitted = cast(int, payload.get("omitted", 0)) + cast(int, payload.get("history_omitted", 0))
    for index, raw in enumerate(ordered):
        rows, bad, _ = collect({"rows": [raw]}, view)
        dropped += bad
        if not rows:
            continue
        length = len(json.dumps(rows[0], allow_nan=False).encode()) + 2
        if len(selected) == ROW_LIMIT or size + length > BOUND:
            omitted += len(ordered) - index
            break
        selected.append(rows[0])
        size += length
    return {"rows": selected, "dropped": dropped, "omitted": omitted}
