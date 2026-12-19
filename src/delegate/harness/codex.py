"""Native access and synchronous hook policy."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

import any_agent as agent
from any_agent.harnesses import codex_quota
from any_agent.policy_hook import PolicyHook, deny, hook_input
from any_shell_policy import git_write, read_only_check

from delegate.catalog import MODELS
from delegate.harnesses import Adapter, Extras, Filters, QuotaReader

if TYPE_CHECKING:
    from delegate.registry import Request

HOOK_FLAG = "--codex"


def quota_reader() -> QuotaReader | None:
    reader = getattr(codex_quota, "read_fresh", None)
    return cast("QuotaReader", reader) if callable(reader) else None


def options(request: Request) -> Extras:
    return {
        "access_policy": agent.CodexAccess(
            sandbox=agent.CodexSandbox(request.sandbox),
            approval=agent.CodexApproval.NEVER,
            ignore_user_config=True,
            ignore_rules=True,
            skip_git_repo_check=True,
            compaction_token_limit=250_000,
            network=False if request.sandbox == "workspace-write" else None,
            policy_hook=PolicyHook(
                command=(
                    sys.executable,
                    str(Path(__file__).resolve().parents[1] / "policy.py"),
                    HOOK_FLAG,
                    *(() if request.write else ("--read-only",)),
                ),
                on_failure="block",
            ),
        ),
    }


def hook_problem(raw: str, read_only: bool, policy: Filters) -> str | None:
    """Deny proven mutations before execution; unclassified commands remain observable."""
    call = hook_input(raw)
    if call.tool == "shell":
        if why := policy.secret_hit(call.command) or policy.foreign_process(call.command) or git_write(call.command):
            return why
        check = read_only_check(call.command) if read_only else None
        return check.detail if check and check.kind == "fatal" else None
    if call.name in ("edit", "write") and read_only:
        return "read-only step"
    return next((hit for path in call.paths if (hit := policy.secret_path(path, ""))), None)


def hook_main(policy: Filters) -> int:
    try:
        raw = sys.stdin.read()
        why = hook_problem(raw, "--read-only" in sys.argv, policy)
    except Exception:
        print("invalid hook input or policy failure", file=sys.stderr)
        return 1
    if why:
        policy.record_block(raw, "read_only" if "--read-only" in sys.argv else "policy")
        print(deny("blocked by delegate: " + why))
    return 0


ADAPTER = Adapter(
    agent.CodexHarness,
    None,
    MODELS["codex"],
    ("open", "sandboxed"),
    lambda env, root: agent.CodexHarness(env=env),
    options=options,
    sandbox_modes={"open": "danger-full-access", "sandboxed": "workspace-write"},
    config_dirs=(".codex",),
    auth_files=(r"\.codex/auth\.json",),
    instruction_files=("AGENTS.md",),
    redact_formats=(r"sk-[A-Za-z0-9_-]{16,}",),
    hook_flag=HOOK_FLAG,
    hook=hook_main,
    quota_reader=quota_reader,
    quota_sources=("codex", "codex:codex_other", "codex:codex_review"),
)
