"""Bounded, redacted task display text."""

import re
import time
import unicodedata
from pathlib import PurePosixPath

from .activity import redact
from .catalog import CATALOG
from .evidence import compact, verification_text
from .records import ActivitySummary, Session
from .registry import TERMINAL
from .stuck import is_stuck


def sanitized(text: str) -> str:
    text = re.sub(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\|$)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]", "", text)
    text = "".join(c for c in text if c.isspace() or not unicodedata.category(c).startswith("C"))
    return redact(text)


def clean(text: str, limit: int) -> str:
    return " ".join(sanitized(text).split())[:limit]


def output_tail(text: str) -> list[str]:
    # Redact before splitting or truncating: names and values may span lines.
    return [line for raw in sanitized(text).splitlines() if (line := clean(raw, 80))][-3:]


def last_command(text: str) -> str:
    command, _, args = clean(text, len(text)).partition(" ")
    return clean(PurePosixPath(command).name + " " + args, 30)


def task_message(row: Session, summary: ActivitySummary, now: float) -> str:
    model = row.get("actual_model") or row["model"]
    model = next((alias for alias, pair in CATALOG.items() if pair == (row["harness"], model)), model)
    title = clean(row.get("title") or "", 48) or row["session_id"][:8]
    if title == "newline probe":  # TEMPORARY: measure which break characters /tasks renders (remove after 2026-12-15 test)
        marks = ["\u2028", "\u2029", "\u000b", "\u000c", "\u0085", "\r", "<br>"]
        return "▶ newline probe · " + " | ".join(f"{n}1{m}{n}2" for n, m in zip("ABCDEGI", marks, strict=True))
    identity = f" · {clean(row.get('role') or '', 12)} · {clean(model, 24)}"
    state = row["state"]
    glyph = "⏳"
    end = row.get("ended_at") or row["updated_at"] if state in TERMINAL else now
    elapsed = max(0, int(end - (row.get("started_at") or row["created_at"])))
    duration = f"{elapsed}s" if elapsed < 60 else f"{elapsed // 60}m"
    reason = row.get("reason") or ""
    queue = re.fullmatch(r"queued: provider .+ busy \((\d+) of (\d+)\)", reason)
    if state not in TERMINAL and (state == "queued" or queue):
        detail = "queued" + (f" · provider busy {queue[1]}/{queue[2]}" if queue else "")
    elif state in TERMINAL:
        glyph = {"done": "✅", "stopped": "⏹"}.get(state, "❌")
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
        glyph = "⏹"
        detail = "stop requested · " + duration
    elif is_stuck(row, now):
        glyph = "⚠️"
        last = summary.get("last_activity_at") or row.get("started_at") or row["created_at"]
        detail = f"no activity {max(0, int(now - last)) // 60}m"
    elif row.get("phase") == "verifying" or state == "verifying":
        detail = "verifying · " + duration
    elif state == "running":
        glyph = "▶"
        detail = f"running · {summary.get('commands', {}).get('total', 0)} commands · {duration}"
        if command := summary.get("last_command"):
            detail += " · last: " + last_command(command)
    else:
        detail = ("launching" if state == "launching" else "unknown") + " · " + duration
    detail = detail[:64]
    title = title[: 116 - len(glyph) - len(identity) - len(detail)]
    # Claude Code folds newlines into spaces in /tasks, so parts are joined by one visible separator.
    lines = [f"{glyph} {title}{identity} · {detail}"]
    if brief := row.get("brief_preview"):
        lines.append("in: " + clean(brief, 40))
    if state != "stopped" and not row.get("stop_requested"):
        tail = output_tail(row.get("answer_preview") or "") if state in TERMINAL else summary.get("output_tail", [])
        lines.extend("→ " + clean(line, 60) for line in output_tail("\n".join(tail))[-1:])
    return " ┃ ".join(lines)[:300]


def recent(rows: list[Session], all_rows: bool = False) -> tuple[list[Session], int]:
    cutoff = time.time() - 7 * 86400
    ordered = sorted(rows, key=lambda r: r["created_at"], reverse=True)
    shown = ordered if all_rows else [r for r in ordered if r["created_at"] >= cutoff][:10]
    shown = ordered if all_rows else [r for r in ordered if r in shown or (r["state"] in TERMINAL and not r.get("delivered"))]
    return shown, len(rows) - len(shown)


def session_line(row: Session) -> str:
    row = row | {"state": "stuck" if is_stuck(row) else row["state"]}
    model = row.get("actual_model") or row["model"] or "default"
    title = " ".join((row.get("title") or "untitled").split())[:80]
    tokens = row.get("tokens") or {}
    usage = f"{compact(tokens.get('in'))} in / {compact(tokens.get('out'))} out"
    outcome = row.get("outcome")
    reason = outcome.get("reason", "") if outcome else ""
    problem = reason or next(iter(row.get("problems") or []), "")
    problem = row.get("reason") or " ".join(problem.split())[:60]
    text = f"{row['session_id'][:8]} {row['state']} {model} · {title} · {usage}"
    text += f" · sandbox: {row['sandbox']}" if row.get("sandbox") else ""
    text += " · " + verification_text(row, short=True) if row.get("role") == "build" else ""
    text += " · outstanding" if row["state"] in TERMINAL and not row.get("delivered") else ""
    return text + (" · " + problem if problem else "")


def sessions_text(rows: list[Session], all_rows: bool = False, corrupt: dict[str, str] | None = None) -> str:
    shown, older = recent(rows, all_rows)
    text = "Sessions:\n" + "\n".join(session_line(row) for row in shown) if shown else "No sessions"
    text += "".join(f"\ncorrupt: {session}: {reason}" for session, reason in (corrupt or {}).items())
    return text + (f"\n+{older} older; scope=all for more" if older else "")
