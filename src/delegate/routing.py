"""Model tiers and machine-local overrides. No model discovery."""

import json
import os
from collections.abc import Mapping
from dataclasses import replace

from any_agent.readiness import Readiness
from app_dirs import config_dir

from . import context, harnesses, lanes, projects
from .catalog import CATALOG, EXPLICIT_TIERS, TIERS, TRAINING_VALUES, login_hint
from .registry import Request, component

type Providers = dict[tuple[str, str], tuple[str, int]]

ROLES = {"scout": ("low", "low"), "build": ("mid", "medium"), "think": ("high", "high")}

LIMITS = {"rate_limited", "credit_exhausted"}


def settings(
    env: Mapping[str, str] | None = None,
) -> tuple[dict[str, list[str]], dict[str, str], Providers, dict[str, str], context.Caps]:
    modes = {name: adapter.modes[0] for name, adapter in harnesses.ADAPTERS.items()}
    effective = {name: list(aliases) for name, aliases in TIERS.items()}
    path = config_dir("delegate", env=env) / "models.json"
    try:
        value = json.loads(path.read_text())
    except FileNotFoundError:
        return effective, modes, {}, {}, context.Caps()
    if not isinstance(value, dict) or set(value) - {"tiers", "sandbox", "providers", "training", "context"}:
        raise ValueError("models.json must contain only tiers, sandbox, providers, training and context objects")
    for key in ("tiers", "sandbox", "providers", "training"):
        if not isinstance(value.get(key, {}), dict):
            raise ValueError("models.json must contain a " + key + " object")
    modes.update(sandbox_overrides(value.get("sandbox", {})))
    effective.update(tier_overrides(value.get("tiers", {})))
    return (
        effective,
        modes,
        provider_overrides(value.get("providers", {})),
        training_overrides(value.get("training", {})),
        context.parse(value.get("context", {}), resolve),
    )


def training_overrides(value: dict[str, object]) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for name, fact in value.items():
        if name not in harnesses.ADAPTERS:
            raise ValueError("unknown training harness: " + name)
        if not isinstance(fact, str) or fact not in TRAINING_VALUES:
            raise ValueError("training must be no, yes or unknown: " + name)
        overrides[name] = fact
    return overrides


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
        if name not in harnesses.ADAPTERS:
            raise ValueError("unknown sandbox harness: " + name)
        if not isinstance(mode, str) or mode not in ("open", "sandboxed"):
            raise ValueError("sandbox must be open or sandboxed: " + name)
        if mode not in harnesses.ADAPTERS[name].modes:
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
    if tail and head.casefold() in harnesses.ADAPTERS:
        return head.casefold(), tail
    for harness, model in CATALOG.values():
        if model and model == key:
            return harness, model
    raise ValueError(f"unknown model {key!r}; use {', '.join(CATALOG)} or harness:model-id")


def explicit(
    role: str,
    selector: str,
    effective: dict[str, list[str]],
    env: dict[str, str],
    lane: lanes.Lane | None,
    rule: projects.Rule | None,
    overrides: Mapping[str, str],
) -> tuple[str, str]:
    named = resolve(selector)
    projects.check(rule, role, named, True, lane, overrides)
    if lane and named[0] != lane.harness:
        raise ValueError("lane boundary: " + lane.name)
    if (
        not (rule and role in rule.roles)
        and named in CATALOG.values()
        and not any(CATALOG[a] == named for a in EXPLICIT_TIERS)
        and not any(CATALOG[a] == named for aliases in effective.values() for a in aliases)
    ):
        raise ValueError(f"model {selector!r} unavailable: not in any tier")
    ready, detail, probe = ready_model(named, env, lane)
    if not ready:
        upgrade = f"; upgrade: {probe.harness_version.upgrade}" if probe.harness_version else ""
        raise ValueError(f"model {selector} is not ready: {detail}{upgrade}")
    return named


def select(
    role: str, env: dict[str, str] | None = None, selector: str = "", lane: lanes.Lane | None = None, cwd: str = ""
) -> tuple[tuple[str, str], ...]:
    if role not in ROLES:
        raise ValueError("unknown role: " + role)
    env = dict(os.environ) if env is None else env
    effective, _modes, _providers, overrides, _context = settings(env)
    rule = projects.select(cwd, lanes.load(env), env) if cwd else None
    policy = rule.roles.get(role) if rule else None
    tier, _effort = ROLES[role]
    if selector:
        return (explicit(role, selector, effective, env, lane, rule, overrides),)
    aliases = policy.tier if policy else effective[tier]
    candidates = [(alias, CATALOG[alias]) for alias in aliases if policy or alias not in EXPLICIT_TIERS]
    if lane:
        candidates = [(alias, pair) for alias, pair in candidates if pair[0] == lane.harness]
    ready_models: list[tuple[str, str]] = []
    reasons: list[str] = []
    for alias, pair in candidates:
        ready, detail = candidate(rule, role, pair, env, lane, overrides)
        if ready:
            ready_models.append(pair)
        else:
            reasons.append(alias + ": " + detail)
    if not ready_models:
        if lane:
            raise ValueError("lane unavailable: " + lane.name + "; " + "; ".join(reasons))
        raise ValueError(f"no ready model in {tier}; " + ("; ".join(reasons) or "tier is empty"))
    return tuple(ready_models)


def candidate(
    rule: projects.Rule | None,
    role: str,
    pair: tuple[str, str],
    env: dict[str, str],
    lane: lanes.Lane | None,
    overrides: Mapping[str, str],
) -> tuple[bool, str]:
    try:
        projects.check(rule, role, pair, False, lane, overrides)
    except ValueError as exc:
        return False, str(exc)
    ready, detail, _probe = ready_model(pair, env, lane)
    return ready, detail


def ready_model(pair: tuple[str, str], env: dict[str, str], lane: lanes.Lane | None = None) -> tuple[bool, str, Readiness]:
    if lane:
        if pair[0] != lane.harness:
            raise ValueError("lane boundary: " + lane.name)
        if lane.env and not env.get(lane.env):
            raise ValueError("missing credential environment variable: " + lane.env)
        lanes.check_login_folder(lane)
        options: dict[str, str] = {"login_dir": lane.login_dir} if lane.login_dir else {}
        ready, detail, probe = harnesses.ADAPTERS[pair[0]].ready(pair[1], env, auth=lane.kind, api_key_env=lane.env, **options)
        if not ready and lane.login_dir and probe.stage == "login":
            raise ValueError(f"lane {lane.name}: login unavailable; {login_hint(lane.harness, True)}")
        detail = "lane unavailable: " + lane.name if not ready else detail
    else:
        ready, detail, probe = harnesses.ADAPTERS[pair[0]].ready(pair[1], env)
    if not ready and probe.stage == "login":
        detail += "; " + login_hint(pair[0])
    return ready, detail, probe


def apply(request: Request, pair: tuple[str, str], env: Mapping[str, str] | None = None) -> Request:
    harness, model = pair
    if request.lane_name and pair[0] != request.harness:
        raise ValueError("lane boundary: " + request.lane_name)
    write = request.role == "build"
    vendor, _label = harnesses.ADAPTERS[harness].access(write, sandbox(env)[harness])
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
