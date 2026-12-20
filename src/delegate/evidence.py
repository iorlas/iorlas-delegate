"""Command evidence, script-computed session diagnostics and compact token usage."""

import json
import re
from collections.abc import Mapping, Sequence

from any_agent.activity import Activity, decode, fold_commands
from any_agent.command import CommandReason, command_word

from . import policy_blocks
from .records import Outcome, Session, Tokens

DIAGNOSTICS = {
    CommandReason.DENIED: "sandbox denial",
    CommandReason.CRASHED: "crash",
    CommandReason.MISSING_TOOL: "missing tool",
    CommandReason.MISSING_FILE: "missing file",
    CommandReason.NETWORK: "network failure",
}
STOP_LABELS = {"read_only": "read-only violation", "secrets": "secret path", "policy": "policy violation"}


def failure_text(outcome: Outcome | None) -> str:
    if not outcome:
        return ""
    label = STOP_LABELS.get(outcome["reason"], outcome["reason"].replace("_", " "))
    return label + (": " + outcome["detail"] if outcome.get("detail") else "")


def problems_text(row: Session) -> str:
    return "problems: " + "; ".join(row["result"]["problems"]) if row["result"].get("problems") else ""


def result_text(row: Session) -> str:
    """Shared closing diagnostics for sessions and task completion."""
    parts: list[str] = []
    outcome = row["result"].get("outcome")
    if outcome:
        parts.append(outcome["reason"] + " · " + failure_text(outcome))
        if outcome["reason"] == "read_only":
            parts.append(
                f"Read-only policy stopped this run: {outcome.get('detail') or 'read-only step'}. "
                "Commands may already have executed. For an authorized file write, start a new run with role=build "
                "and inspect partial work first. For analysis, request final text. Plain resume keeps the same restriction."
            )
    if diagnostic := problems_text(row):
        parts.append(diagnostic)
    if row["liveness"]["state"] == "done" and row["result"].get("full_answer"):
        parts.append("full answer: " + row["result"]["full_answer"])
    return " · ".join(parts)


def finished_commands(activity: Sequence[Mapping[str, object]]) -> tuple[Activity, ...]:
    """Decode persisted evidence and retain scoped attempt ids when folding command pairs."""
    return fold_commands(item for raw in activity if (item := decode(json.dumps(raw))) is not None)


def policy_problems(findings: list[str]) -> list[str]:
    """One run-level diagnostic, retaining first-seen order and showing at most five findings."""
    unique = list(dict.fromkeys(findings))
    if not unique:
        return []
    suffix = f" +{len(unique) - 5} more" if len(unique) > 5 else ""
    return ["command policy findings: " + ", ".join(unique[:5]) + suffix]


def command_diagnostics(
    activity: Sequence[Mapping[str, object]],
    policy_findings: list[str] | None = None,
    blocks: Sequence[Mapping[str, object]] = (),
) -> tuple[list[str], dict[str, int]]:
    """Summarize typed failures (at most five strings) plus one command-policy diagnostic."""
    blocked = policy_blocks.summary(blocks)
    extra = policy_problems(policy_findings or [])
    finished = [item for item in finished_commands(activity) if not policy_blocks.matches(item, blocks)]
    failed = [item for item in finished if (meaning := item.exit_meaning) is not None and meaning.kind == "failed"]
    counts = {"total": len(finished), "failed": len(failed)}
    if not failed:
        return blocked + extra, counts
    found = [f"{len(failed)} of {len(finished)} commands failed"]
    for item in failed:
        reason = item.reason
        label = DIAGNOSTICS.get(reason) if reason is not None else None
        if reason is CommandReason.MISSING_TOOL:
            pattern = r"(?:command not found:\s*)([\w.-]+)|([\w./-]+): command not found(?!:)"
            match = re.search(pattern, item.output or "", re.IGNORECASE)
            tool = (match[1] or match[2]) if match else command_word(item.text)
            label = "missing tool" + (": " + tool if tool else "")
        if reason is CommandReason.MISSING_MODULE:
            label = "Python module unavailable: " + (item.module or "unknown")
        if label and label not in found:
            found.append(label)
    return blocked + found[:5] + extra, counts


def problems(
    activity: Sequence[Mapping[str, object]],
    policy_findings: list[str] | None = None,
    blocks: Sequence[Mapping[str, object]] = (),
) -> list[str]:
    return command_diagnostics(activity, policy_findings, blocks)[0]


def compact(value: int | None) -> str:
    if value is None:
        return "?"
    for scale, suffix in ((1000000, "M"), (1000, "k")):
        if value >= scale:
            return f"{value / scale:.1f}".removesuffix(".0") + suffix
    return str(value)


def tokens_text(tokens: Tokens) -> str:
    """Fresh + cached input / visible output + reasoning; a part the harness did not report is not shown."""
    incoming, cached, outgoing, thinking = (tokens.get(k) for k in ("in", "cached", "out", "reasoning"))
    if incoming is None and outgoing is None:
        return ""
    ins = compact(incoming)
    if incoming is not None and cached is not None:
        ins = f"{compact(max(incoming - cached, 0))} fresh + {compact(cached)} cached"
    outs = compact(outgoing)
    if outgoing is not None and thinking is not None:
        outs = f"{compact(max(outgoing - thinking, 0))} out + {compact(thinking)} reasoning"
    else:
        outs += " out"
    return f" · {ins} in / {outs}"


def verification_text(row: Session, *, short: bool = False) -> str:
    if row["identity"].get("role") != "build":
        return ""
    receipt = row["result"].get("verification")
    if not receipt or receipt.get("v") != 1:
        return "? unverified · no verification receipt"
    verdict = receipt.get("disposition", "unverified")
    tree = (receipt.get("candidate") or {}).get("tree", "")[:8]
    if short:
        return verdict + ("@" + tree if tree else "")
    glyph = {"accepted": "✓", "rejected": "✗", "superseded": "↻"}.get(verdict, "?")
    checks, gate = receipt.get("checks", []), receipt.get("gate") or {}
    detail = receipt.get("reason", "missing verification evidence")
    if checks and verdict in ("accepted", "rejected"):
        detail = str(gate.get("name", "gate")) + f" · exit {checks[0].get('rc')}"
    files = len((receipt.get("candidate") or {}).get("changes", []))
    return f"{glyph} {verdict} · {detail}" + (f" · tree {tree} · {files} files" if tree else "")
