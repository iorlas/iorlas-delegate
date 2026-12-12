"""Model tiers and machine-local overrides. No model discovery."""

import json
import os
from collections.abc import Mapping
from dataclasses import replace

from app_dirs import config_dir

from . import harnesses
from .registry import Request

LIMITS = {"rate_limited", "credit_exhausted"}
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
ROLES = {"scout": ("low", "low"), "build": ("mid", "medium"), "think": ("high", "high")}
TIERS = {
    "low": ["luna", "haiku", "deepseek", "grok", "glm"],
    "mid": ["sol", "sonnet"],
    # Sol first for the existing default, then Opus, Astra and Fable for independent capacity before alternate models.
    "high": ["sol", "opus", "astra", "fable"],
}


def tiers(env: Mapping[str, str] | None = None) -> dict[str, list[str]]:
    effective = {name: list(aliases) for name, aliases in TIERS.items()}
    path = config_dir("delegate", env=env) / "models.json"
    try:
        value = json.loads(path.read_text())
    except FileNotFoundError:
        return effective
    if not isinstance(value, dict) or set(value) != {"tiers"} or not isinstance(value["tiers"], dict):
        raise ValueError("models.json must contain only a tiers object")
    for name, aliases in value["tiers"].items():
        if name not in TIERS:
            raise ValueError("unknown tier: " + name)
        if not isinstance(aliases, list):
            raise ValueError("tier must be a list: " + name)
        for alias in aliases:
            if not isinstance(alias, str) or alias not in CATALOG:
                raise ValueError(f"unknown alias: {alias!r}")
        effective[name] = aliases
    for name, aliases in effective.items():
        if len(set(aliases)) != len(aliases):
            raise ValueError("duplicate alias in tier: " + name)
    return effective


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


def select(role: str, env: dict[str, str] | None = None, selector: str = "") -> tuple[tuple[str, str], ...]:
    if role not in ROLES:
        raise ValueError("unknown role: " + role)
    env = dict(os.environ) if env is None else env
    effective = tiers(env)
    tier, _effort = ROLES[role]
    named = resolve(selector) if selector else None
    if named:
        # A shared model explicitly named selects its highest tier; role-only runs keep the role's tier.
        tier = next((name for name in reversed(effective) if any(CATALOG[a] == named for a in effective[name])), "")
        if not tier and named in CATALOG.values():
            raise ValueError(f"model {selector!r} unavailable: not in any tier")
        tier = tier or ROLES[role][0]
    candidates = [(alias, CATALOG[alias]) for alias in effective[tier] if CATALOG[alias] != named]
    if named:
        candidates.insert(0, (selector, named))
    ready_models: list[tuple[str, str]] = []
    reasons: list[str] = []
    for alias, pair in candidates:
        ready, detail, _exe = harnesses.ready(*pair, env)
        if ready:
            ready_models.append(pair)
        else:
            reasons.append(alias + ": " + detail)
    if not ready_models:
        raise ValueError(f"no ready model in {tier}; " + ("; ".join(reasons) or "tier is empty"))
    return tuple(ready_models)


def apply(request: Request, pair: tuple[str, str]) -> Request:
    harness, model = pair
    return replace(
        request,
        harness=harness,
        model=model,
        effort=ROLES[request.role][1],
        exe="",
        resume=None,
        harness_root="",
        write=request.role == "build",
        sandbox="workspace-write" if request.role == "build" else "read-only",
    )
