"""Fixed role suggestions and a machine-local burn order. No model discovery."""

import json
import os
from collections.abc import Mapping
from dataclasses import replace

from app_dirs import config_dir

from . import harnesses
from .registry import Request

LIMITS = {"rate_limited", "credit_exhausted"}
DEFAULT_ORDER = ("codex", "deepseek", "grok", "claude")
# IDs copied from the retired skills/delegate/routing.json (api fields).
MODELS = {
    "scout": ("gpt-6-luna", "claude-haiku-5-5"),
    "implement": ("gpt-6.1-sol", "claude-sonnet-5-5"),
    "review": ("gpt-6.1-sol", "claude-sonnet-5-5"),
    "design": ("gpt-6.1-sol", "claude-opus-5-5"),
}
EFFORT = {"scout": "low", "implement": "medium", "review": "high", "design": "high"}
PROVIDER_MODELS = {
    "deepseek": "opencode/deepseek-v4.1-flash-free",
    "grok": "xai/grok-4.7",
    "zai": "zai-coding-plan/glm-5.3",
    "opencode": "",
}


def order(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    path = config_dir("delegate", env=env) / "preferences.json"
    try:
        value = json.loads(path.read_text())
    except FileNotFoundError:
        return DEFAULT_ORDER
    if not isinstance(value, dict) or set(value) != {"order"}:
        raise ValueError("preferences.json must contain only order")
    names = value["order"]
    if not isinstance(names, list) or not names or any(not isinstance(n, str) or n not in harnesses.NAMES for n in names):
        raise ValueError("order must be a nonempty list of supported harness names")
    if len(set(names)) != len(names):
        raise ValueError("duplicate harness in order")
    return tuple(names)


def suggestion(role: str, name: str) -> tuple[str, str, str]:
    if role not in MODELS:
        raise ValueError("unknown role: " + role)
    codex, claude = MODELS[role]
    model = codex if name == "codex" else claude if name == "claude" else PROVIDER_MODELS[name]
    return name, model, EFFORT[role]


def select(role: str, env: dict[str, str] | None = None) -> tuple[str, ...]:
    env = dict(os.environ) if env is None else env
    names = order(env)
    candidates: list[str] = []
    reasons: list[str] = []
    for name in names:
        _, model, _ = suggestion(role, name)
        ready, detail, _exe = harnesses.ready(name, model, env)
        if ready:
            candidates.append(name)
        else:
            reasons.append(name + ": " + detail)
    if not candidates:
        raise ValueError("no ready harness; " + "; ".join(reasons))
    return tuple(candidates)


def apply(request: Request, name: str) -> Request:
    harness, model, effort = suggestion(request.role, name)
    return replace(
        request,
        harness=harness,
        model=model,
        effort=effort,
        exe="",
        resume=None,
        harness_root="",
        write=request.role == "implement",
        sandbox="workspace-write" if request.role == "implement" else "read-only",
    )
