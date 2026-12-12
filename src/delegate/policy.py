"""Delegate-owned accident filters and harness access choices."""

import json
import shlex
import sys
from pathlib import Path
from typing import Any, TypedDict

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __import__("delegate")

import any_agent as agent

from delegate.matchers import secret_hit
from delegate.registry import Request
from delegate.shell import foreign_process, git_write, read_only_problem

RULES = (
    "Git belongs to the coordinator: no commits, branches, worktrees, merges, resets, stashes, tags or pushes. "
    "Never read credential files (.env except examples, ~/.ssh, ~/.aws, tokens, keychains). "
    "Do not delegate recursively. A sandbox denial must be reported, never worked around. "
)


def problem(tool: str | None, inputs: dict[str, Any], read_only: bool) -> agent.Outcome | None:
    fields = ("command",) if tool == "Bash" else ("file_path", "path")
    values = [str(inputs.get(k) or "") for k in fields]
    hit = next((hit for value in values if (hit := secret_hit(value if tool == "Bash" else shlex.quote(value)))), None)
    if hit:
        return agent.Outcome("secrets", hit, "ours")
    if tool == "Bash":
        cmd = str(inputs.get("command") or "")
        if why := git_write(cmd):
            return agent.Outcome("policy", why, "ours")
        if why := read_only_problem(cmd) if read_only else foreign_process(cmd):
            return agent.Outcome("read_only" if read_only else "policy", why, "ours")
    if read_only and tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return agent.Outcome("read_only", "read-only step", "ours")
    return None


def stream_policy(event: Any, read_only: bool = False) -> agent.Outcome | None:
    if isinstance(event, agent.events.Cmd):
        return problem("Bash", {"command": event.text}, read_only)
    if isinstance(event, agent.events.Tool):
        return problem("Edit" if event.name == "edit" else event.name, {"path": event.arg}, read_only)
    return None


class Filter:
    """Adapt typed violations to the shelf's string callback without losing their reason."""

    def __init__(self, read_only: bool) -> None:
        self.read_only = read_only
        self.hit: agent.Outcome | None = None

    def __call__(self, event: Any) -> str | None:
        hit = stream_policy(event, self.read_only)
        if hit and self.hit is None:
            self.hit = hit
        return hit.detail if hit else None


def instructions(cwd: str) -> str:
    parts: list[str] = []
    folder = Path(cwd).resolve()
    chain = [folder]
    while not (folder / ".git").exists() and folder != folder.parent:
        folder = folder.parent
        chain.append(folder)
    for folder in reversed(chain):
        for name in ("AGENTS.md", "CLAUDE.md"):
            path = folder / name
            if path.is_file():
                parts.append(f"\n{path}:\n" + path.read_text())
                break
    return "".join(parts)


class Extras(TypedDict, total=False):
    access_policy: agent.AccessPolicy
    access: list[str]
    settings: str


def inputs(request: Request) -> Extras:
    if request.harness == "codex":
        return {
            "access_policy": agent.CodexAccess(
                sandbox=agent.CodexSandbox(request.sandbox),
                approval=agent.CodexApproval.NEVER,
                ignore_user_config=True,
                ignore_rules=True,
                network=False if request.sandbox == "workspace-write" else None,
            ),
            # A detached worker runs in whatever directory the caller names; git trust is delegate's own snapshot, not Codex's.
            "access": ["--skip-git-repo-check"],
        }
    if request.harness == "claude":
        command = shlex.join([sys.executable, str(Path(__file__).resolve()), *([] if request.write else ["--read-only"])])
        settings = json.dumps({"hooks": {"PreToolUse": [{"matcher": "", "hooks": [{"type": "command", "command": command}]}]}})
        return {"settings": settings}
    return {}


def main():
    try:
        data = json.load(sys.stdin)
        why = problem(data.get("tool_name"), data.get("tool_input") or {}, "--read-only" in sys.argv)
    except (ValueError, TypeError, AttributeError):
        why = agent.Outcome("policy", "invalid hook input", "ours")
    if why:
        print("blocked by delegate: " + ("secret path: " if why.reason == "secrets" else "") + why.detail, file=sys.stderr)
    return 2 if why else 0


if __name__ == "__main__":
    sys.exit(main())
