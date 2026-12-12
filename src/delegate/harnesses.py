"""Provider profiles and fail-closed readiness, using only any-agent probes."""

from collections.abc import Mapping
from pathlib import Path

import any_agent as agent
from any_agent.readiness import readiness

NAMES = ("codex", "deepseek", "grok", "claude", "opencode", "zai", "pi")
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


def ready(name: str, model: str, env: dict[str, str]) -> tuple[bool, str, str]:
    evidence = readiness(make(name, env), env, model=model)
    if evidence.state == "ready":
        return True, "", evidence.executable or ""
    if name == "pi" and evidence.state == "unverified":
        return True, "provider login unverified: " + evidence.reason, evidence.executable or ""
    return False, evidence.reason, ""
