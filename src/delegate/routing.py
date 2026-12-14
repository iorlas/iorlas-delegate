"""Model tiers and machine-local overrides. No model discovery."""

import json
import os
from collections.abc import Mapping
from dataclasses import replace

from app_dirs import config_dir

from . import harnesses
from .access import access, weaker
from .registry import Request, component

type Providers = dict[tuple[str, str], tuple[str, int]]

LIMITS = {"rate_limited", "credit_exhausted"}
# One catalog: alias -> (harness, model id). `fable` is the Claude-native name; its full id is not verified.
CATALOG = {
    "sol": ("codex", "gpt-6.1-sol"),
    "luna": ("codex", "gpt-6-luna"),
    "astra": ("codex", "gpt-6.3-astra"),
    "sonnet": ("claude", "claude-sonnet-5-5"),
    "haiku": ("claude", "claude-haiku-5-5"),
    "opus": ("claude", "claude-opus-5-5"),
    "fable": ("claude", "fable"),
    "deepseek": ("deepseek", "opencode/deepseek-v4.1-flash-free"),
    "grok": ("grok", "xai/grok-4.7"),
    "glm": ("zai", "zai-coding-plan/glm-5.3"),
    "opencode": ("opencode", ""),
    "pi": ("pi", ""),
    "qwen": ("pi", "m5/qwen4-oq4e"),
    "qwen-open": ("pi", "m5/qwen4-uncensored"),
}
EXPLICIT_TIERS = {"qwen": "low", "qwen-open": "low"}
ROLES = {"scout": ("low", "low"), "build": ("mid", "medium"), "think": ("high", "high")}
TIERS = {
    "low": ["luna", "haiku", "deepseek", "grok", "glm"],
    "mid": ["sol", "sonnet"],
    # Sol first for the existing default, then Opus, Astra and Fable for independent capacity before alternate models.
    "high": ["sol", "opus", "astra", "fable"],
}

SANDBOX = {name: "sandboxed" if name in harnesses.PROFILES else "open" for name in harnesses.NAMES}


def settings(env: Mapping[str, str] | None = None) -> tuple[dict[str, list[str]], dict[str, str], Providers]:
    modes = dict(SANDBOX)
    effective = {name: list(aliases) for name, aliases in TIERS.items()}
    path = config_dir("delegate", env=env) / "models.json"
    try:
        value = json.loads(path.read_text())
    except FileNotFoundError:
        return effective, modes, {}
    if not isinstance(value, dict) or set(value) - {"tiers", "sandbox", "providers"}:
        raise ValueError("models.json must contain only tiers, sandbox and providers objects")
    for key in ("tiers", "sandbox", "providers"):
        if not isinstance(value.get(key, {}), dict):
            raise ValueError("models.json must contain a " + key + " object")
    modes.update(sandbox_overrides(value.get("sandbox", {})))
    effective.update(tier_overrides(value.get("tiers", {})))
    return effective, modes, provider_overrides(value.get("providers", {}))


def provider_overrides(value: dict[str, object]) -> Providers:
    providers: Providers = {}
    for name, spec in value.items():
        component(name)  # Provider names become lock-file components.
        if not isinstance(spec, dict) or set(spec) != {"parallel", "models"}:
            raise ValueError("provider must contain only parallel and models: " + name)
        parallel, models = spec["parallel"], spec["models"]
        if type(parallel) is not int or parallel < 1:
            raise ValueError("provider parallel must be an integer >=1: " + name)
        if not isinstance(models, list):
            raise ValueError("provider models must be a list: " + name)
        for model in models:
            if not isinstance(model, str):
                raise ValueError(f"unknown alias or model id: {model!r}")
            pair = resolve(model)
            if pair in providers:
                raise ValueError("duplicate model in providers: " + model)
            providers[pair] = (name, parallel)
    return providers


def sandbox_overrides(value: dict[str, object]) -> dict[str, str]:
    modes: dict[str, str] = {}
    for name, mode in value.items():
        if name not in harnesses.NAMES:
            raise ValueError("unknown sandbox harness: " + name)
        if not isinstance(mode, str) or mode not in ("open", "sandboxed"):
            raise ValueError("sandbox must be open or sandboxed: " + name)
        if name != "codex" and mode != SANDBOX[name]:
            raise ValueError("sandbox mode unsupported by harness: " + name + ": " + mode)
        modes[name] = mode
    return modes


def tier_overrides(value: dict[str, object]) -> dict[str, list[str]]:
    tiers: dict[str, list[str]] = {}
    for name, aliases in value.items():
        if name not in TIERS:
            raise ValueError("unknown tier: " + name)
        if not isinstance(aliases, list):
            raise ValueError("tier must be a list: " + name)
        selected: list[str] = []
        for alias in aliases:
            if not isinstance(alias, str) or alias not in CATALOG:
                raise ValueError(f"unknown alias: {alias!r}")
            selected.append(alias)
        if len(set(aliases)) != len(aliases):
            raise ValueError("duplicate alias in tier: " + name)
        tiers[name] = selected
    return tiers


def tiers(env: Mapping[str, str] | None = None) -> dict[str, list[str]]:
    return settings(env)[0]


def sandbox(env: Mapping[str, str] | None = None) -> dict[str, str]:
    return settings(env)[1]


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
    if selector:
        named = resolve(selector)
        if (
            named in CATALOG.values()
            and named[0] != "pi"
            and not any(CATALOG[a] == named for aliases in effective.values() for a in aliases)
        ):
            raise ValueError(f"model {selector!r} unavailable: not in any tier")
        ready, detail, probe = harnesses.ready(*named, env)
        if not ready:
            upgrade = f"; upgrade: {probe.harness_version.upgrade}" if probe.harness_version else ""
            raise ValueError(f"model {selector} is not ready: {detail}{upgrade}")
        return (named,)
    candidates = [(alias, CATALOG[alias]) for alias in effective[tier] if alias not in EXPLICIT_TIERS]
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


def apply(request: Request, pair: tuple[str, str], env: Mapping[str, str] | None = None) -> Request:
    harness, model = pair
    write = request.role == "build"
    # Only Codex has a configurable mode; its read-only roles are clamped again by Request.
    codex_open = harness == "codex" and sandbox(env)[harness] == "open"
    vendor = "" if harness == "pi" else ("danger-full-access" if codex_open else "workspace-write") if write else "read-only"
    level = access(harness, write, vendor)
    if request.floor and (why := weaker(request.floor, level)):
        raise ValueError(f"{harness}:{model or 'native'} skipped, {why}")
    return replace(
        request,
        harness=harness,
        model=model,
        effort=ROLES[request.role][1],
        exe="",
        resume=None,
        harness_root="",
        write=write,
        sandbox=vendor,
    )
