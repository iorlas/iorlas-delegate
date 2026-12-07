"""Bounded, escaped session snapshots shared by MCP and localhost."""

import html
import json
import time
from pathlib import Path
from typing import Any

from . import ui
from .registry import Record, Registry

URI = "ui://delegate/panel.html"
META = "delegate/html"
TEMPLATE = Path(__file__).with_name("panel.html").read_text()
ACTIVE = {"running", "launching"}


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def line_text(raw: str) -> str:
    try:
        item = json.loads(raw)
        return f"{item['k']} {item['s']}: {item['t']}"
    except (ValueError, KeyError, TypeError):
        return raw


def tail(row: Record) -> str:
    scoped = Registry(row["parent_id"])
    path = scoped.file(scoped.path(row["session_id"]), "activity.jsonl")
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            length = stream.tell()
            stream.seek(max(0, length - 8192))
            data = stream.read(8192)
        lines = data.splitlines(keepends=True)
        if length > 8192:
            lines = lines[1:]
        return "\n".join(
            line_text(line.decode("utf-8", "replace").rstrip())[:400] for line in [line for line in lines if line.endswith(b"\n")][-12:]
        )
    except FileNotFoundError:
        return ""


FIELDS = (
    "session_id",
    "parent_id",
    "host_session_id",
    "title",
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
)


def button(row: Record) -> str:
    return (
        '<button data-select="'
        + esc(row["session_id"])
        + '" data-state="'
        + esc(row["state"])
        + '">● '
        + esc((row.get("title") or row["session_id"][:8])[:160])
        + " · "
        + esc(row["state"])
        + "</button>"
    )


def snapshot(registry: Registry, selected: str | None = None, url: str = "", bounded: bool = True) -> str:
    rows = sorted(registry.list_all(), key=lambda r: (r["state"] not in ACTIVE, -r["created_at"]))

    tabs = "".join(button(r) for r in rows if r["parent_id"] == registry.parent)
    groups: list[str] = []
    for parent in dict.fromkeys(r["parent_id"] for r in rows):
        group = [r for r in rows if r["parent_id"] == parent]
        opened = " open" if any(r["state"] in ACTIVE for r in group) else ""
        groups.append(
            "<details"
            + opened
            + "><summary>Parent "
            + esc(parent)
            + " · host "
            + esc(group[0].get("host_session_id"))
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
        data.append(entry)
    payload = ui.script_value({"rows": data, "parent": registry.parent, "selected": selected, "at": time.time(), "url": url})
    fragment = (
        '<nav aria-label="This parent">'
        + tabs
        + "</nav><aside hidden><h3>All machine sessions</h3>"
        + "".join(groups)
        + '</aside><section id="session"></section><script type="application/json" id="snapshot">'
        + payload
        + "</script>"
    )
    if bounded and len(json.dumps(fragment).encode()) > 70000:
        # No silent missing sessions: keep a compact directory, point to the live page.
        compact = [{k: r[k] for k in ("session_id", "parent_id", "state")} for r in rows]
        fragment = (
            "<p>Snapshot exceeds size limit. Open manage page for full session details.</p><pre>" + esc(json.dumps(compact)) + "</pre>"
        )
        if bounded and len(json.dumps(fragment).encode()) > 70000:
            fragment = "<p>Snapshot exceeds size limit. Open manage page to list all sessions.</p>"
    if 'id="snapshot"' not in fragment and url:
        fragment += '<button data-action="manage" data-url="' + esc(url) + '">Open manage page</button>'
    return fragment


def page(fragment: str, url: str = "", local: bool = False) -> str:
    template = TEMPLATE.replace("<!--URL-->", esc(url))
    return ui.shell(template, fragment, local=local, meta_key=META, app_name="delegate")
