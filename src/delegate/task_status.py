"""Bounded, redacted task display text."""

import re
import time
from pathlib import PurePosixPath

from any_agent.command import command_word
from any_printable import one_line, strip_ansi

from .activity import redact
from .catalog import CATALOG
from .evidence import compact, verification_text
from .records import ActivitySummary, CurrentActivity, Session, updated
from .registry import TERMINAL
from .stuck import is_stuck

ROLES = {"scout": "🔭 ", "build": "🔨 ", "think": "🧠 "}
# Unknown labels (verb()'s "using <tool>") take the "running" glyph.
ACTIVITY = {
    "thinking": "💭",
    "testing": "🧪",
    "checking": "🔍",
    "editing": "✏️",
    "searching": "🔎",
    "reading": "📖",
    "building": "🏗️",
    "running": "⚙️",
    "browsing": "🌐",
}


def sanitized(text: str) -> str:
    return redact(strip_ansi(text))


def clean(text: str, limit: int) -> str:
    return one_line(sanitized(text), limit)


def output_tail(text: str) -> list[str]:
    # Redact before splitting or truncating: names and values may span lines.
    return [line for raw in sanitized(text).splitlines() if (line := clean(raw, 90))][-3:]


def last_command(text: str) -> str:
    command, _, args = clean(text, len(text)).partition(" ")
    return clean(PurePosixPath(command).name + " " + args, 32)


def verb(current: CurrentActivity) -> str:
    if current["kind"] == "tool":
        name = current["name"].lower()
        groups = (
            ("reading", {"read"}),
            ("editing", {"edit", "write", "multiedit", "apply_patch"}),
            ("searching", {"grep", "glob", "search", "ls"}),
            ("browsing", {"web", "webfetch", "websearch"}),
        )
        return next((label for label, names in groups if name in names), "using " + current["name"])
    return command_verb(current["text"])


def command_verb(text: str) -> str:
    word = command_word(text) or PurePosixPath(next(iter(text.split()), "")).name
    if re.search(r"\b(pytest|unittest|jest|vitest|rspec|tox|nox)\b", text) or re.search(
        r"\b(go|cargo|npm|pnpm|yarn|bun|dotnet|just|make|uv run)\s+(?:run\s+)?(?:test|check)\b", text
    ):
        return "testing"
    if re.search(r"\b(ruff|eslint|mypy|pyright|pyrefly|tsc|biome|clippy|shellcheck)\b", text):
        return "checking"
    if word in {"apply_patch", "tee", "patch", "mv", "cp", "rm", "mkdir", "touch"} or re.search(r"\bsed\s+-i", text):
        return "editing"
    if word in {"rg", "grep", "find", "fd", "ag"} or re.search(r"\bgit\s+grep\b", text):
        return "searching"
    if word in {"cat", "sed", "head", "tail", "nl", "ls", "wc", "tree", "jq", "stat"} or re.search(
        r"\bgit\s+(show|log|diff|status|blame)\b", text
    ):
        return "reading"
    return "building" if word in {"make", "npm", "pnpm", "yarn", "bun", "uv", "pip", "cargo", "go", "docker"} else "running"


def duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes = seconds // 60
    return f"{minutes}m" if minutes < 60 else f"{minutes // 60}h{minutes % 60:02d}m"


def current_command(current: CurrentActivity) -> str:
    text = sanitized(current["text"])
    return clean(PurePosixPath(text).name, 32) if current["kind"] == "tool" else last_command(text)


def terminal_detail(row: Session) -> tuple[str, str]:
    state = row["liveness"]["state"]
    glyph = {"done": "✅", "stopped": "⏹"}.get(state, "❌")
    if (
        state == "done"
        and row["identity"].get("role") == "build"
        and (row["result"].get("verification") or {}).get("disposition") == "rejected"
    ):
        glyph = "⚠️"
    detail = {"stopped": "cancelled", "interrupted": "failed"}.get(state, state)
    if detail == "failed":
        label = {
            "rate_limited": "rate limited",
            "credit_exhausted": "credit exhausted",
            "hung": "timed out",
            "read_only": "policy stop",
            "secrets": "policy stop",
            "policy": "policy stop",
        }.get((row["result"].get("outcome") or {}).get("reason", ""), "worker error")
        detail += ": " + label
    return glyph, detail


def live_detail(row: Session, summary: ActivitySummary, now: float) -> tuple[str, str]:
    state = row["liveness"]["state"]
    glyph = "⏳"
    current = summary.get("current")
    reason = row["liveness"].get("reason") or ""
    queue = re.fullmatch(r"queued: provider .+ busy \((\d+) of (\d+)\)", reason)
    if row["liveness"].get("stop_requested"):
        glyph = "⏹"
        detail = "stopping"
    elif is_stuck(row, now):
        glyph = "⚠️"
        last = summary.get("last_activity_at") or row["liveness"].get("started_at") or row["liveness"]["created_at"]
        detail = f"quiet {max(0, int(now - last)) // 60}m" + (" in: " + current_command(current) if current else "")
    elif state == "queued" or queue:
        detail = "queued" + (f", provider busy {queue[1]}/{queue[2]}" if queue else "")
    elif row["liveness"].get("phase") == "verifying" or state == "verifying":
        detail = "verifying"
    elif state == "running":
        glyph = "▶"
        label = verb(current) if current else "thinking"
        detail = f"{ACTIVITY.get(label, ACTIVITY['running'])} {label}" + (": " + current_command(current) if current else "")
        if current and now - current["at"] >= 60:
            detail += " (" + duration(now - current["at"]) + ")"
    else:
        detail = "launching" if state == "launching" else "unknown"
    return glyph, detail


def task_message(row: Session, summary: ActivitySummary, now: float) -> str:
    model = row["result"].get("actual_model") or row["launch"]["model"]
    model = next((alias for alias, pair in CATALOG.items() if pair == (row["launch"]["harness"], model)), model)
    title = clean(row["identity"].get("title") or "", 40) or row["identity"]["session_id"][:8]
    role, state = row["identity"].get("role") or "", row["liveness"]["state"]
    end = row["liveness"].get("ended_at") or row["liveness"]["updated_at"] if state in TERMINAL else now
    elapsed = duration(end - (row["liveness"].get("started_at") or row["liveness"]["created_at"]))
    receipt = row["result"].get("verification") if role == "build" else None
    glyph, detail = terminal_detail(row) if state in TERMINAL else live_detail(row, summary, now)
    parts = [f"{glyph} {ROLES.get(role, '')}{title}", clean(detail, 50), elapsed]
    commands = summary.get("commands", {})
    if commands.get("total"):
        parts.append(f"{commands['total']} cmds" + (f", {commands['failed']} failed" if commands.get("failed") else ""))
    if state in TERMINAL and receipt:
        parts.append(f"gate {receipt['disposition']}, {len((receipt.get('candidate') or {}).get('changes', []))} files")
    if state in TERMINAL and (tokens := row["usage"].get("tokens")) and any(tokens.get(k) is not None for k in ("in", "out")):
        parts.append(f"{compact(tokens.get('in'))} in/{compact(tokens.get('out'))} out")
    parts.append(clean(model.rsplit("/", 1)[-1], 16))
    message = " · ".join(parts)
    if state != "stopped" and not row["liveness"].get("stop_requested"):
        if state in TERMINAL:
            say = next((line for line in sanitized(row["result"].get("answer_preview") or "").splitlines() if line.strip()), "")
            say = say.lstrip("# *->`\t")
        else:
            say = next(iter(reversed(summary.get("output_tail", []))), "")
        if say := clean(say, 90):
            message += " ┃ → " + say
    return message[:300]


def recent(rows: list[Session], all_rows: bool = False) -> tuple[list[Session], int]:
    cutoff = time.time() - 7 * 86400
    ordered = sorted(rows, key=lambda r: r["liveness"]["created_at"], reverse=True)
    shown = ordered if all_rows else [r for r in ordered if r["liveness"]["created_at"] >= cutoff][:10]
    shown = (
        ordered
        if all_rows
        else [r for r in ordered if r in shown or (r["liveness"]["state"] in TERMINAL and not r["liveness"].get("delivered"))]
    )
    return shown, len(rows) - len(shown)


def resumable(row: Session) -> bool:
    return row["liveness"]["state"] in TERMINAL and bool(row["result"].get("vendor_ref"))


def session_line(row: Session) -> str:
    row = updated(row, liveness={"state": "stuck" if is_stuck(row) else row["liveness"]["state"]})
    model = row["result"].get("actual_model") or row["launch"]["model"] or "default"
    title = " ".join((row["identity"].get("title") or "untitled").split())[:80]
    tokens = row["usage"].get("tokens") or {}
    usage = f"{compact(tokens.get('in'))} in / {compact(tokens.get('out'))} out"
    outcome = row["result"].get("outcome")
    reason = outcome.get("reason", "") if outcome else ""
    problem = reason or next(iter(row["result"].get("problems") or []), "")
    problem = row["liveness"].get("reason") or " ".join(problem.split())[:60]
    text = f"{row['identity']['session_id'][:8]} {row['liveness']['state']} {model} · {title} · {usage}"
    text += " · resumable" if resumable(row) else ""
    text += f" · sandbox: {row['launch']['sandbox']}" if row["launch"].get("sandbox") else ""
    text += " · " + verification_text(row, short=True) if row["identity"].get("role") == "build" else ""
    text += " · outstanding" if row["liveness"]["state"] in TERMINAL and not row["liveness"].get("delivered") else ""
    return text + (" · " + problem if problem else "")


def sessions_text(rows: list[Session], all_rows: bool = False, corrupt: dict[str, str] | None = None) -> str:
    shown, older = recent(rows, all_rows)
    text = "Sessions:\n" + "\n".join(session_line(row) for row in shown) if shown else "No sessions"
    text += "".join(f"\ncorrupt: {session}: {reason}" for session, reason in (corrupt or {}).items())
    return text + (f"\n+{older} older; scope=all for more" if older else "")
