"""Escaped session snapshots for the live page."""

import html
import json
import time
from pathlib import Path
from typing import Any

from . import evidence, quota
from .evidence import tokens_text
from .registry import Record, Registry, owner_label

TEMPLATE = Path(__file__).with_name("panel.html").read_text()
ACTIVE = {"running", "launching"}
EMOJI = {"launching": "🚀", "running": "🟢", "done": "✅", "failed": "❌", "stopped": "⏹️", "interrupted": "⚠️", "unknown": "❓"}


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def script_value(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


LINES = 40
WINDOW = 16384


def tail(row: Record) -> list[Record]:
    """The last LINES complete activity lines, parsed; an unparseable line keeps its raw text."""
    scoped = Registry(row["parent_id"])
    path = scoped.file(scoped.path(row["session_id"]), "activity.jsonl")
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            length = stream.tell()
            stream.seek(max(0, length - WINDOW))
            data = stream.read(WINDOW)
    except FileNotFoundError:
        length, data = 0, b""
    lines = data.splitlines(keepends=True)
    if length > WINDOW:
        lines = lines[1:]
    found: list[Record] = []
    for line in [line for line in lines if line.endswith(b"\n")][-LINES:]:
        raw = line.decode("utf-8", "replace").rstrip()
        try:
            item = json.loads(raw)
            kept = {k: v for k, v in item.items() if k in ("k", "s", "t", "at", "d", "x", "id", "out", "out_cut", "reason")}
            kept["t"] = str(item["t"])[:1500]
            if item.get("k") == "command":
                kept["result"] = evidence.command_result(item)
            found.append(kept)
        except (ValueError, KeyError, TypeError, AttributeError):
            found.append({"k": "raw", "s": "", "t": raw[:1500]})
    # Timeline caps messages, and a long JSON line may exceed WINDOW. The result holds the full final answer.
    result = scoped.file(scoped.path(row["session_id"]), "result.json")
    if result.exists():
        text = json.loads(result.read_text()).get("summary", {}).get("text")
        if text:
            last = next((item for item in reversed(found) if item.get("k") == "message"), None)
            if last is None:
                found.append({"k": "message", "s": "finished", "t": text})
            else:
                last["t"] = text
    return found


def brief_text(row: Record) -> str:
    try:
        return Path(row["session_dir"], "brief.txt").read_text()[:2000]
    except OSError:
        return ""


FIELDS = (
    "session_id",
    "parent_id",
    "host_session_id",
    "title",
    "owner",
    "requested",
    "host",
    "state",
    "cwd",
    "harness",
    "model",
    "effort",
    "actual_model",
    "actual_effort",
    "brief",
    "session_dir",
    "started_at",
    "ended_at",
    "created_at",
    "supervisor",
    "worker",
    "transcript",
    "problems",
    "tokens",
    "turns",
)


def button(row: Record) -> str:
    return (
        '<button data-select="'
        + esc(row["session_id"])
        + '" data-state="'
        + esc(row["state"])
        + '" title="'
        + esc("; ".join(row.get("problems", [])))
        + '">'
        + EMOJI.get(row["state"], "•")
        + " "
        + esc((row.get("title") or row["session_id"][:8])[:160])
        + ' <small data-at="'
        + esc(row["created_at"])
        + '" data-h="'
        + esc(f"{row['harness']}/{row.get('actual_model') or row['model'] or 'default'}")
        + '">'
        + esc(row["state"] + tokens_text(row.get("tokens", {})))
        + "</small></button>"
    )


def snapshot(registry: Registry) -> str:
    rows = sorted(registry.list_all(), key=lambda r: (r["state"] not in ACTIVE, -r["created_at"]))

    groups: list[str] = []
    for parent in dict.fromkeys(r["parent_id"] for r in rows):
        group = [r for r in rows if r["parent_id"] == parent]
        groups.append(
            '<details class="owner" open><summary>'
            + esc(owner_label(next((r for r in group if r.get("owner")), group[0])))
            + "</summary>"
            + "".join(button(r) for r in group)
            + "</details>"
        )
    # Full records live in inert JSON; textContent renders every worker-controlled string.
    data: list[Record] = []
    for row in rows:
        entry = {k: (v[:800] if isinstance(v, str) else v) for k, v in row.items() if k in FIELDS}
        entry["activity_path"] = str(Path(row["session_dir"]) / "activity.jsonl")
        entry["activity"] = tail(row)
        entry["brief_text"] = brief_text(row)
        entry["tokens_text"] = tokens_text(row.get("tokens", {}))
        data.append(entry)
    payload = script_value({"rows": data, "at": time.time(), "quota": quota.snapshot()})
    fragment = (
        '<aside><div class="brand"><i>✻</i>Delegate</div><div id="notice"></div><div id="quota"></div>'
        + "".join(groups)
        + '</aside><section id="session"></section><script type="application/json" id="snapshot">'
        + payload
        + "</script>"
    )
    return fragment


def page(fragment: str) -> str:
    return TEMPLATE.replace("<!--SNAPSHOT-->", fragment)
