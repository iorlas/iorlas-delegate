"""Provider profiles and fail-closed readiness, using only any-agent probes."""

from collections.abc import Mapping
from pathlib import Path
from typing import cast

import any_agent as agent
from any_agent.harnesses.opencode_sandbox import preflight
from child_env import NotFound, find

NAMES = ("codex", "deepseek", "grok", "claude", "opencode", "zai", "pi")
# any-agent 0.26.0's README establishes the PI JSON/launch contract against this exact CLI.
PI_PIN = agent.HarnessPin(kind="pi", version="1.8.0")
PROFILES = {
    "deepseek": agent.Profile(providers=("opencode",), own_data=True, price="free"),
    "grok": agent.Profile(providers=("xai",), auth_key="xai"),
    "zai": agent.Profile(providers=("zai-coding-plan",), price="unknown", auth_key="zai-coding-plan", need_key=True),
    # A generic explicit OpenCode request uses the native default, never a fabricated model ID.
    "opencode": agent.Profile(),
}


class ObservedPi(agent.PiHarness):
    # Shelf gates callbacks to Tool by default, excluding PI's bash Cmd events. Observe both through object;
    # our filter ignores unrelated events. This is after-the-fact evidence, never pre-execution authorization.
    secret_event: type = object


def make(
    name: str, env: Mapping[str, str], root: Path | None = None
) -> agent.Harness:
    if name in PROFILES:
        return agent.OpenCodeHarness(PROFILES[name], root=root, env=env)
    if name == "codex":
        return agent.CodexHarness(env=env)
    if name == "claude":
        return agent.ClaudeHarness(env=env)
    if name == "pi":
        return ObservedPi(env=env)
    raise ValueError("unknown harness: " + name)


def executable(name: str, harness: agent.Harness, env: dict[str, str]) -> str:
    if name not in PROFILES:
        exe = str(find(name, env).path)
        if name == "pi":
            agent.require_pin(PI_PIN, exe, env)
        return exe
    opencode = cast(agent.OpenCodeHarness, harness)
    exe = opencode.find_exe()
    if not opencode.supported():
        raise ValueError("command sandbox unavailable")
    if problem := preflight():
        raise ValueError(problem)
    return exe


def ready(name: str, model: str, env: dict[str, str]) -> tuple[bool, str, str]:
    harness = make(name, env)
    try:
        exe = executable(name, harness, env)
        ok, why = harness.login_probe(5)
        if name == "pi" and ok is None:
            # PI cannot verify credentials across providers. Admit the pinned CLI with an explicit warning;
            # the first request reports any auth failure, without inspecting credentials or blocking on ambiguity.
            return True, "provider login unverified: " + why, exe
        if ok is not True:
            return False, why, ""
        if name == "deepseek":
            opencode = cast(agent.OpenCodeHarness, harness)
            opencode.exe = exe
            if not opencode.free_model_ok(model, env):
                return False, "exact free model unavailable or no longer free", ""
        return True, "", exe
    except (OSError, NotFound, ValueError, RuntimeError, agent.HarnessDriftError) as exc:
        return False, str(exc), ""
