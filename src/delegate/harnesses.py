"""Provider profiles and fail-closed readiness, using only any-agent probes."""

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


def make(name, env, root=None):
    if name in PROFILES:
        return agent.OpenCodeHarness(PROFILES[name], root=root, env=env)
    if name == "codex":
        return agent.CodexHarness(env=env)
    if name == "claude":
        return agent.ClaudeHarness(env=env)
    raise ValueError("unknown harness: " + name)


def ready(name, model, env):
    harness = make(name, env)
    try:
        exe = harness.find_exe() if name in PROFILES else str(find(name, env).path)
        if name in PROFILES:
            if not harness.supported():
                return False, "command sandbox unavailable", ""
            problem = preflight()
            if problem:
                return False, problem, ""
        ok, why = harness.login_probe(5)
        if ok is not True:
            return False, why, ""
        if name == "deepseek":
            harness.exe = exe
            if not harness.free_model_ok(model, env):
                return False, "exact free model unavailable or no longer free", ""
        return True, "", exe
    except (OSError, NotFound, ValueError, RuntimeError) as exc:
        return False, str(exc), ""
