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
# One catalog: alias -> (harness, model id). `fable` is the Claude-native name; its full id is not verified.
CATALOG = {
    "sol": ("codex", "gpt-6.1-sol"),
    "luna": ("codex", "gpt-6-luna"),
    "astra": ("codex", "gpt-6-astra"),
    "sonnet": ("claude", "claude-sonnet-5-5"),
    "haiku": ("claude", "claude-haiku-5-5"),
    "opus": ("claude", "claude-opus-5-5"),
    "fable": ("claude", "fable"),
    "deepseek": ("deepseek", "opencode/deepseek-v4.1-flash-free"),
    "grok": ("grok", "xai/grok-4.7"),
    "glm": ("zai", "zai-coding-plan/glm-5.3"),
    "opencode": ("opencode", ""),
}
# Role -> (codex alias, claude alias); other harnesses use their own catalog entry.
MODELS = {"scout": ("luna", "haiku"), "implement": ("sol", "sonnet"), "review": ("sol", "sonnet"), "design": ("sol", "opus")}
EFFORT = {"scout": "low", "implement": "medium", "review": "high", "design": "high"}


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


def resolve(selector: str) -> tuple[str, str]:
    """Alias (case-insensitive), a cataloged model id, or `harness:model-id` -> (harness, model id)."""
    key = selector.strip()
    if key.casefold() in CATALOG:
        return CATALOG[key.casefold()]
    head, _, tail = key.partition(":")
    if tail and head.casefold() in harnesses.NAMES:
        return head.casefold(), tail
    for harness, model in CATALOG.values():
        if model and model == key:
            return harness, model
    raise ValueError(f"unknown model {key!r}; use {', '.join(CATALOG)} or harness:model-id")


def suggestion(role: str, name: str) -> tuple[str, str, str]:
    if role not in MODELS:
        raise ValueError("unknown role: " + role)
    codex, claude = MODELS[role]
    alias = codex if name == "codex" else claude if name == "claude" else {"zai": "glm"}.get(name, name)
    return name, CATALOG[alias][1], EFFORT[role]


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


def apply(request: Request, name: str, model: str | None = None) -> Request:
    harness, suggested, effort = suggestion(request.role, name)
    model = suggested if model is None else model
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
