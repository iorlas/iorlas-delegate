"""Delegate-owned accident filters and harness access choices."""

import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import TypedDict

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __import__("delegate")

import any_agent as agent
from any_agent.policy_hook import PolicyHook, deny, hook_input
from any_shell_policy import git_write, parse, read_only_check, shell_text
from stream_proc import stop_pid

from delegate import policy_blocks
from delegate.harnesses import AUTH_FILE_RE, INSTRUCTION_FILES
from delegate.process import invoke
from delegate.registry import Request

# Paths a worker must never touch: credentials outside the repo and .env files in it (.env.example and kin are fine). A tripwire for
# accidents and lazy injections, not a boundary: a determined worker can spell a path so it does not match.
SECRET_RE = re.compile(
    r"\.ssh\b|\.gnupg\b|\.aws\b|\.azure\b|\.config/gh\b|\.docker/config\.json|\.netrc\b|\.git-credentials\b|"
    rf"{AUTH_FILE_RE}|Library/Keychains|(?<![\w.-])\.env(?:\.(?!(?:example|sample|template|dist)\b)[\w-]+)?(?![\w.-])"
)

READ_ONLY_HELP = (
    "this step is read-only: use cat, rg, jq, head/tail, ls, wc, sort, diff, print-only sed, "
    "git diff/log/show/status/blame/grep/ls-files or find without -exec/-delete. "
    "find -exec/-delete, writes and output redirects are denied to prevent arbitrary execution or mutation; "
    "substitutions must also be read-only. "
    "Stopping foreign processes is denied because only worker-owned processes may be stopped."
)


def secret_hit(text: str | None) -> str | None:
    """Match candidate path arguments, never printed text, search patterns or heredoc data."""
    regions = shell_text(text or "")
    if regions is None or parse(text or "") is None:
        return None  # Unparsable text is not hard evidence of a credential-path argument.
    return next((hit for body in regions.substitutions if (hit := secret_hit(body))), None) or _secret_arguments(regions.text)


def _secret_arguments(text: str) -> str | None:
    cwd = ""
    for command in parse(text) or []:
        for word in command.path_arguments:
            if hit := _secret_path(word, cwd):
                return hit
        if command.name == "cd" and len(command.words) == 2:
            cwd = posixpath.normpath(posixpath.join(cwd, command.words[1]))
    return None


def _secret_path(word: str, cwd: str) -> str | None:
    path = word.partition("=")[2] if word.startswith("-") and "=" in word else word
    path = path.replace("${HOME}/", "$HOME/")
    if any(c in path for c in "\n\r\t'\"(){};") or (" " in path and not path.startswith(("/", "~/", "$HOME/"))):
        return None
    path = posixpath.normpath(posixpath.join(cwd, path))
    for match in SECRET_RE.finditer(path):
        if (match.start() == 0 or path[match.start() - 1] == "/") and path[match.end() : match.end() + 1] in {"", "/"}:
            return match.group()
    return None


def carries(shown: str, attempt: str) -> bool:
    return bool(re.search(rf"(?:^|\s)DELEGATE_POLICY_ATTEMPT={re.escape(attempt)}(?:\s|$)", shown))


def _ps(*args: str) -> str:
    try:
        return invoke(subprocess.run, ["ps", "eww", *args, "-o", "command="], capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def owned(pid: str) -> bool:
    """Daemons inherit the attempt token through their environment, even after reparenting or setsid."""
    attempt = os.environ.get("DELEGATE_POLICY_ATTEMPT")
    return bool(attempt and pid.isdigit() and carries(_ps("-p", pid), attempt))


def sweep(attempt: str) -> None:
    """At run end stop every process whose environment carries this attempt's token; the one reader is `ps eww`.

    The shared console server is started from the orchestrator's environment, never a worker's, so it carries no token.
    """
    for line in _ps("-A", "-o", "pid=").splitlines():
        pid, _, shown = line.strip().partition(" ")
        if pid.isdigit() and int(pid) != os.getpid() and carries(shown, attempt):
            stop_pid(int(pid))


def foreign_process(text: str) -> str | None:
    """A worker may stop its own shell jobs and processes carrying its attempt token, never someone else's."""
    for command in parse(text) or []:
        args = [word for word in command.words[1:] if not word.startswith("-")]
        own = command.name == "kill" and args and all(word.startswith(("$!", "%")) or owned(word) for word in args)
        if command.name in {"kill", "killall", "pkill"} and not own:
            return "cannot stop processes this worker did not start"
    return None


RULES = (
    "Git belongs to the coordinator: no commits, branches, worktrees, merges, resets, stashes, tags or pushes. "
    "Never read credential files (.env except examples, ~/.ssh, ~/.aws, tokens, keychains). "
    "Do not delegate recursively. A sandbox denial must be reported, never worked around. "
)


def problem(tool: str | None, inputs: dict[str, object], read_only: bool, hook: bool = False) -> agent.Outcome | None:
    """`hook`: the pre-execution filter, the only place a stop request is checkable and a denial recoverable."""
    fields = ("command",) if tool == "Bash" else ("file_path", "path")
    values = [str(inputs.get(k) or "") for k in fields]
    hit = next((hit for value in values if (hit := secret_hit(value if tool == "Bash" else "cat " + shlex.quote(value)))), None)
    if hit:
        return agent.Outcome("read_only" if read_only else "secrets", hit, "ours")
    if hook and tool == "Bash" and (why := foreign_process(str(inputs.get("command") or ""))):
        return agent.Outcome("read_only" if read_only else "policy", why, "ours")
    if tool == "Bash" and (why := command_problem(str(inputs.get("command") or ""), read_only)):
        return agent.Outcome("read_only" if read_only else "policy", why, "ours")
    if read_only and tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return agent.Outcome("read_only", "read-only step", "ours")
    return None


def command_problem(cmd: str, read_only: bool) -> str | None:
    if parse(cmd) is None:
        return "unparsable command"
    if read_only:
        check = read_only_check(cmd)
        return check.detail if check.kind != "ok" else None
    return git_write(cmd)


def tool_path(arg: str | None) -> str:
    """PI preserves JSON arguments: inspect the path, never replacement text or search patterns."""
    try:
        value = json.loads(arg or "")
    except ValueError:
        return arg or ""
    if isinstance(value, dict):
        path = value.get("path", "")
        return path if isinstance(path, str) else ""
    return arg or ""


def stream_policy(event: object, read_only: bool = False, findings: list[str] | None = None) -> agent.Outcome | None:
    """After execution, text findings are evidence to record, never reasons to terminate."""
    if isinstance(event, agent.events.Cmd):
        if hit := secret_hit(event.text):
            return agent.Outcome("read_only" if read_only else "secrets", hit, "ours")
        check = read_only_check(event.text) if read_only else None
        detail = check.detail if check and check.kind != "ok" else git_write(event.text) if not read_only else None
        details = [f"`{word}` is not a reading command" for word in check.words] if check and check.words else [detail]
        for detail in details:
            record_finding(findings, detail)
    if isinstance(event, agent.events.Tool):
        if hit := secret_hit("cat " + shlex.quote(tool_path(event.arg))):
            return agent.Outcome("read_only" if read_only else "secrets", hit, "ours")
        if read_only and event.name in ("edit", "write", "Edit", "Write", "MultiEdit", "NotebookEdit"):
            record_finding(findings, "reported file edit in read-only role")
    return None


def record_finding(findings: list[str] | None, detail: str | None) -> None:
    """Bound stored diagnostics as well as the displayed summary; never store full commands."""
    if findings is not None and detail:
        detail = " ".join(detail.split())[:160]
        if detail not in findings and len(findings) < 100:
            findings.append(detail)


class Filter:
    """Adapt typed violations to the shelf's string callback without losing their reason."""

    def __init__(self, read_only: bool, after_fact: bool = False) -> None:
        self.read_only = read_only
        self.findings: list[str] = []
        self.after_fact = after_fact
        self.hit: agent.Outcome | None = None

    def __call__(self, event: object) -> str | None:
        if self.after_fact:
            hit = stream_policy(event, self.read_only, self.findings)
        elif isinstance(event, agent.events.Cmd):
            hit = problem("Bash", {"command": event.text}, self.read_only)
        elif isinstance(event, agent.events.Tool):
            hit = problem("Edit" if event.name == "edit" else event.name, {"path": event.arg}, self.read_only)
        else:
            hit = None
        if hit and self.hit is None:
            self.hit = hit
        return hit.detail if hit else None


def instructions(cwd: str, write: bool) -> str:
    parts: list[str] = []
    folder = Path(cwd).resolve()
    chain = [folder]
    while not (folder / ".git").exists() and folder != folder.parent:
        folder = folder.parent
        chain.append(folder)
    for folder in reversed(chain):
        for name in INSTRUCTION_FILES:
            path = folder / name
            if path.is_file():
                parts.append(f"\n{path}:\n" + path.read_text())
                break
    if not write:
        parts.append(
            "\nReturn your whole result as the final message text. Do not create or edit any file and do not run repository "
            "bookkeeping or task-tracker commands, even if project instructions say to; if file output was requested, "
            "give the full contents in your answer and say you could not save it."
        )
    return "".join(parts)


def brief_instruction(brief: str) -> str:
    return (
        f"After any context compaction and before the final answer, reread {Path(brief).resolve()} "
        "and re-check acceptance criteria and WHAT ELSE."
    )


class Extras(TypedDict, total=False):
    access_policy: agent.AccessPolicy
    access: list[str]
    settings: str


def inputs(request: Request) -> Extras:
    if request.harness == "pi":
        return {"access_policy": agent.PiAccess(trust_project=False)}
    if request.harness == "codex":
        return {
            "access_policy": agent.CodexAccess(
                sandbox=agent.CodexSandbox(request.sandbox),
                approval=agent.CodexApproval.NEVER,
                ignore_user_config=True,
                ignore_rules=True,
                compaction_token_limit=250_000,
                network=False if request.sandbox == "workspace-write" else None,
                policy_hook=PolicyHook(
                    command=(sys.executable, str(Path(__file__).resolve()), "--codex", *(() if request.write else ("--read-only",))),
                    on_failure="block",
                ),
            ),
            # A detached worker runs in whatever directory the caller names; git trust is delegate's own snapshot, not Codex's.
            "access": ["--skip-git-repo-check"],
        }
    if request.harness == "claude":
        command = shlex.join([sys.executable, str(Path(__file__).resolve()), *([] if request.write else ["--read-only"])])
        hooks = {"PreToolUse": [{"matcher": "", "hooks": [{"type": "command", "command": command}]}]}
        # --restricted confines file tools to cwd; the saved brief (reread pin) lives in the session dir.
        allow = {"additionalDirectories": [str(Path(request.brief).resolve().parent)]}
        settings = json.dumps({"hooks": hooks, "permissions": allow})
        return {"settings": settings}
    return {}


def codex_problem(raw: str, read_only: bool) -> str | None:
    """Deny proven mutations before execution; unclassified commands remain observable."""
    call = hook_input(raw)
    if call.tool == "shell":
        if why := secret_hit(call.command) or foreign_process(call.command) or git_write(call.command):
            return why
        check = read_only_check(call.command) if read_only else None
        return check.detail if check and check.kind == "fatal" else None
    if call.tool == "patch" and read_only:
        return "read-only step"
    return next((hit for path in call.paths if (hit := _secret_path(path, ""))), None)


def codex_main() -> int:
    try:
        raw = sys.stdin.read()
        why = codex_problem(raw, "--read-only" in sys.argv)
    except Exception:
        print("invalid hook input or policy failure", file=sys.stderr)
        return 1
    if why:
        policy_blocks.record(raw, "read_only" if "--read-only" in sys.argv else "policy")
        print(deny("blocked by delegate: " + why))
    return 0


def main():
    if "--codex" in sys.argv:
        return codex_main()
    raw = ""
    try:
        raw = sys.stdin.read()
        data = json.loads(raw)
        why = problem(data.get("tool_name"), data.get("tool_input") or {}, "--read-only" in sys.argv, hook=True)
    except (ValueError, TypeError, AttributeError):
        why = agent.Outcome("policy", "invalid hook input", "ours")
    if why:
        policy_blocks.record(raw, why.reason)
        print("blocked by delegate: " + ("secret path: " if why.reason == "secrets" else "") + why.detail, file=sys.stderr)
    return 2 if why else 0


if __name__ == "__main__":
    sys.exit(main())
