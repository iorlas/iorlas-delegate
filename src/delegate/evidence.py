"""Command evidence, script-computed session diagnostics and compact token usage."""

import re
import shlex
from pathlib import PurePath

from .registry import Record

BENIGN = {"rg": "no match", "grep": "no match", "egrep": "no match", "fgrep": "no match",
          "diff": "differs", "cmp": "differs", "test": "false", "[": "false"}
OK = {"ok", *BENIGN.values()}
DIAGNOSTICS = {"denied": "sandbox denial", "crashed": "crash", "missing_tool": "missing tool",
               "missing_file": "missing file", "network": "network failure"}
STOP_LABELS = {"read_only": "read-only violation", "secrets": "secret path", "policy": "policy violation"}


def failure_text(outcome: Record | None) -> str:
    if not outcome:
        return ""
    label = STOP_LABELS.get(outcome["reason"], outcome["reason"].replace("_", " "))
    return label + (": " + outcome["detail"] if outcome.get("detail") else "")


def problems_text(row: Record) -> str:
    return "problems: " + "; ".join(row["problems"]) if row.get("problems") else ""


def result_text(row: Record) -> str:
    """Shared closing diagnostics for sessions and the background Notify command."""
    parts = []
    outcome = row.get("outcome")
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
    if row["state"] == "done" and row.get("full_answer"):
        parts.append("full answer: " + row["full_answer"])
    return " · ".join(parts)


def command_word(text: str) -> str:
    """First word of the last &&/; segment, including after cd prefixes; never inspect arguments as commands."""
    try:
        shlex.split(text)  # reject malformed quoting before interpreting any segment
        start, end = 0, len(text)
        # Consume quoted/escaped arguments whole, so rg --regexp="a && b" still starts with rg.
        parts = r"""'[^']*'|"(?:\\.|[^"\\])*"|\\.|(?<!\S)\#[^\n]*|&&|;|[&|]+"""
        for match in re.finditer(parts, text):
            word = match[0]
            if word in ("&&", ";"):
                if word == ";" and not shlex.split(text[match.end():], comments=True):
                    end = match.start()
                    break  # a trailing ; preserves the preceding command's status
                start = match.end()
            elif word[0] in "&|":
                return ""  # pipeline/background status needs more than this small rule
        words = shlex.split(text[start:end], comments=True)
        return PurePath(words[0]).name if words else ""
    except (ValueError, IndexError):
        return ""


def command_result(item: Record) -> str | None:
    # This command-aware rule belongs in any-agent later; typed diagnostics always beat a benign exit status.
    reason = item.get("reason")
    if item.get("x") == 1 and reason not in DIAGNOSTICS:
        benign = BENIGN.get(command_word(item.get("t", "")))
        if benign:
            return benign
    return reason


def finished_commands(activity: list[Record]) -> list[Record]:
    """Count finished commands once per id, matching the timeline's start/end pairs."""
    commands = {item.get("id") or i: item for i, item in enumerate(activity) if item.get("k") == "command"}
    return [item for item in commands.values() if item.get("s") == "finished"]


def policy_problems(findings: list[str]) -> list[str]:
    """One run-level diagnostic, retaining first-seen order and showing at most five findings."""
    unique = list(dict.fromkeys(findings))
    if not unique:
        return []
    suffix = f" +{len(unique) - 5} more" if len(unique) > 5 else ""
    return ["command policy findings: " + ", ".join(unique[:5]) + suffix]


def problems(activity: list[Record], policy_findings: list[str] | None = None) -> list[str]:
    """Summarize typed failures (at most five strings) plus one command-policy diagnostic."""
    extra = policy_problems(policy_findings or [])
    finished = finished_commands(activity)
    failed = [item for item in finished if command_result(item) not in OK | {None}]
    if not failed:
        return extra
    found = [f"{len(failed)} of {len(finished)} commands failed"]
    for item in failed:
        reason = command_result(item)
        label = DIAGNOSTICS.get(reason or "")
        if reason == "missing_tool":
            pattern = r"(?:No module named ['\"]?|command not found:\s*)([\w.-]+)|([\w./-]+): command not found(?!:)"
            match = re.search(pattern, item.get("out") or "", re.IGNORECASE)
            tool = (match[1] or match[2]) if match else command_word(item.get("t", ""))
            label = "missing tool" + (": " + tool if tool else "")
        if label and label not in found:
            found.append(label)
    return found[:5] + extra


def compact(value: int | None) -> str:
    if value is None:
        return "?"
    for scale, suffix in ((1000000, "M"), (1000, "k")):
        if value >= scale:
            return f"{value / scale:.1f}".removesuffix(".0") + suffix
    return str(value)


def tokens_text(tokens: Record) -> str:
    incoming, cached, outgoing = (tokens.get(k) for k in ("in", "cached", "out"))
    if incoming is None and outgoing is None:
        return ""
    cache = f" ({min(100, round(100 * cached / incoming))}% cached)" if incoming and cached is not None else ""
    return f" · {compact(incoming)} in{cache} / {compact(outgoing)} out"
