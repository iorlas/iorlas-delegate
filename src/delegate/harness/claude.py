"""Native access and strict read-only hook policy."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

import any_agent as agent
from any_agent.policy_hook import PolicyHook, deny, hook_input

from delegate.catalog import MODELS
from delegate.harnesses import Adapter, Extras, Filters

if TYPE_CHECKING:
    from delegate.registry import Request


def options(request: Request) -> Extras:
    return {
        "access_policy": agent.ClaudeAccess(
            policy_hook=PolicyHook(
                command=(
                    sys.executable,
                    str(Path(__file__).resolve().parents[1] / "policy.py"),
                    *(() if request.write else ("--read-only",)),
                ),
                timeout=60,
            )
        ),
        "read_roots": (str(Path(request.brief).resolve().parent),),
    }


def hook_main(policy: Filters) -> int:
    raw = ""
    try:
        raw = sys.stdin.read()
        why = policy.problem(hook_input(raw), "--read-only" in sys.argv, True)
    except (ValueError, TypeError, AttributeError):
        why = agent.Outcome("policy", "invalid hook input", "ours")
    if why:
        policy.record_block(raw, why.reason)
        print(deny("blocked by delegate: " + ("secret path: " if why.reason == "secrets" else "") + why.detail))
    return 0


ADAPTER = Adapter(
    agent.ClaudeHarness,
    None,
    MODELS["claude"],
    ("open",),
    lambda env, root: agent.ClaudeHarness(env=env),
    options=options,
    context_env="CLAUDE_CODE_AUTO_COMPACT_WINDOW",
    context_minimum=100_000,
    config_dirs=(".claude",),
    instruction_files=("CLAUDE.md",),
    hook=hook_main,
)
