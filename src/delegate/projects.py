"""Machine-local project boundaries and per-role model order."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from . import lanes
from .catalog import CATALOG, TRAINING
from .records import Record

if TYPE_CHECKING:
    from .registry import Request


@dataclass(frozen=True)
class Role:
    tier: tuple[str, ...]
    escalate: tuple[str, ...]


@dataclass(frozen=True)
class Rule:
    root: Path
    route: str
    roles: dict[str, Role]
    allow_training: bool


def aliases(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(alias, str) or alias not in CATALOG for alias in value):
        raise ValueError("projects.json: unknown alias or invalid alias list")
    result = tuple(cast(list[str], value))
    if len(set(result)) != len(result):
        raise ValueError("projects.json: duplicate alias")
    return result


def roles(value: object) -> dict[str, Role]:
    if not isinstance(value, dict) or value.keys() - {"scout", "build", "think"}:
        raise ValueError("projects.json: invalid roles")
    result: dict[str, Role] = {}
    for name, raw in cast(Record, value).items():
        spec = lanes.object_fields(raw, {"tier", "escalate"})
        tier, escalate = aliases(spec["tier"]), aliases(spec["escalate"])
        if not tier or set(tier) & set(escalate):
            raise ValueError("projects.json: empty tier or overlapping escalation aliases")
        result[name] = Role(tier, escalate)
    return result


def parse(value: object, config: lanes.Config | None) -> dict[Path, Rule]:
    raw = lanes.object_fields(value, {"projects"})["projects"]
    if not isinstance(raw, dict):
        raise ValueError("projects.json: projects must be an object")
    result: dict[Path, Rule] = {}
    for path, item in cast(Record, raw).items():
        if not isinstance(path, str) or not Path(path).is_absolute() or ".." in Path(path).parts:
            raise ValueError("projects.json: project paths must be absolute and unambiguous")
        try:
            root = Path(path).resolve()
        except (OSError, ValueError, RuntimeError):
            raise ValueError("projects.json: project path cannot be resolved") from None
        if root in result:
            raise ValueError("projects.json: ambiguous canonical project paths")
        spec = lanes.object_fields(item, set(), {"route", "roles", "allow_training"})
        selected = spec.get("route", "")
        if "route" in spec and (not isinstance(selected, str) or not config or selected not in config.routes):
            raise ValueError("projects.json: project references an unknown route")
        consent = spec.get("allow_training", False)
        if not isinstance(consent, bool):
            raise ValueError("projects.json: allow_training must be boolean")
        result[root] = Rule(root, cast(str, selected), roles(spec.get("roles", {})), consent)
    return result


def select(cwd: str, config: lanes.Config | None, env: Mapping[str, str] | None = None) -> Rule | None:
    try:
        value = lanes.read_config("projects.json", env)
        rules: dict[Path, Rule] = parse(value, config) if value is not None else {}
    except ValueError as exc:
        raise ValueError(str(exc).replace("lanes.json:", "projects.json:")) from None
    path = Path(cwd).resolve()
    matches = [root for root in rules if path.is_relative_to(root)]
    if not matches and config is not None:
        raise ValueError("projects.json: cwd has no project rule")
    return rules[max(matches, key=lambda root: len(root.parts))] if matches else None


def training(harness: str, lane: lanes.Lane | None, overrides: Mapping[str, str]) -> str:
    return lane.training if lane else overrides.get(harness, TRAINING.get(harness, "unknown"))


def check(
    rule: Rule | None, role: str, pair: tuple[str, str], explicit: bool, lane: lanes.Lane | None, overrides: Mapping[str, str]
) -> None:
    alias = next((name for name, model in CATALOG.items() if model == pair), ":".join(pair))
    policy = rule.roles.get(role) if rule else None
    if policy and rule:
        allowed = policy.tier + policy.escalate if explicit else policy.tier
        if pair not in (CATALOG[alias] for alias in allowed):
            raise ValueError(f"project rule {rule.root}: role {role} refuses model {alias}")
    value = training(pair[0], lane, overrides)
    if rule and not rule.allow_training and value != "no":
        raise ValueError(
            f"project rule {rule.root}: role {role}: {alias} ({pair[0]}) may train on prompts (training {value}); "
            'set "training": "no" for it or allow_training in this project'
        )


def selection(cwd: str, env: Mapping[str, str] | None = None) -> tuple[str, lanes.Lane] | None:
    config = lanes.load(env)
    rule = select(cwd, config, env)
    return config.binding(rule.route) if rule and rule.route and config else None


def admit(request: Request, overrides: Mapping[str, str]) -> lanes.Lane | None:
    config = lanes.load()
    rule = select(request.cwd, config)
    selected = config.binding(rule.route) if rule and rule.route and config else None
    lane = config.lanes.get(request.lane_name) if config else None
    if selected and config and lane and any(step.lane == lane.name for step in config.routes[selected[0]]):
        selected = selected[0], lane
    current = (
        (selected[0], selected[1].name, selected[1].kind, selected[1].env, selected[1].harness)
        if selected
        else ("", "", "", "", request.harness)
    )
    if current != (request.route, request.lane_name, request.lane_kind, request.api_key_env, request.harness):
        raise ValueError("lane binding changed or removed")
    check(rule, request.role, (request.harness, request.model), bool(request.requested or request.resume), lane, overrides)
    if lane:
        lanes.check_login_folder(lane)
    return selected[1] if selected else None
