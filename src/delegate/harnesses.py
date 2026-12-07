"""Provider profiles and fail-closed readiness, using only any-agent probes."""

from collections.abc import Mapping
from pathlib import Path
from typing import cast

import any_agent as agent
from any_agent.harnesses.opencode_sandbox import preflight
from child_env import NotFound, find

NAMES = ("codex", "deepseek", "grok", "claude", "opencode", "zai")
PROFILES = {
    "deepseek": agent.Profile(providers=("opencode",), own_data=True, price="free"),
    "grok": agent.Profile(providers=("xai",), auth_key="xai"),
    "zai": agent.Profile(providers=("zai-coding-plan",), price="unknown", auth_key="zai-coding-plan", need_key=True),
    # A generic explicit OpenCode request uses the native default, never a fabricated model ID.
    "opencode": agent.Profile(),
}


def make(
    name: str, env: Mapping[str, str], root: Path | None = None
) -> agent.OpenCodeHarness | agent.CodexHarness | agent.ClaudeHarness:
    if name in PROFILES:
        return agent.OpenCodeHarness(PROFILES[name], root=root, env=env)
    if name == "codex":
        return agent.CodexHarness(env=env)
    if name == "claude":
        return agent.ClaudeHarness(env=env)
    raise ValueError("unknown harness: " + name)


def ready(name: str, model: str, env: dict[str, str]) -> tuple[bool, str, str]:
    harness = make(name, env)
    try:
        if name in PROFILES:
            opencode = cast(agent.OpenCodeHarness, harness)  # make() builds an OpenCodeHarness for every PROFILES name
            exe = opencode.find_exe()
            if not opencode.supported():
                return False, "command sandbox unavailable", ""
            problem = preflight()
            if problem:
                return False, problem, ""
        else:
            exe = str(find(name, env).path)
        ok, why = harness.login_probe(5)
        if ok is not True:
            return False, why, ""
        if name == "deepseek":
            opencode = cast(agent.OpenCodeHarness, harness)
            opencode.exe = exe
            if not opencode.free_model_ok(model, env):
                return False, "exact free model unavailable or no longer free", ""
        return True, "", exe
    except (OSError, NotFound, ValueError, RuntimeError) as exc:
        return False, str(exc), ""
