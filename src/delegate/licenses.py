"""Machine-owned, exclusive Claude license bindings. No credential values are stored."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, cast

from app_dirs import config_dir

from .catalog import LICENSE_KINDS
from .records import Record

if TYPE_CHECKING:
    from .registry import Request

NAME = re.compile(r"[A-Za-z0-9_-]{1,160}")
ENV = re.compile(r"[A-Z_][A-Z0-9_]*")
PRESENCE = "delegate-readiness-presence-check"
_secrets: set[str] = set()  # Only values resolved for this finite supervisor's own launches.


@dataclass(frozen=True)
class License:
    name: str
    harness: str
    kind: str
    env: str = ""
    budget_usd: Decimal | None = None
    period: int | datetime | None = None


@dataclass(frozen=True)
class Step:
    license: str
    spent_usd: Decimal | None = None
    window_exhausted: bool = False


@dataclass(frozen=True)
class Config:
    licenses: dict[str, License]
    sets: dict[str, tuple[Step, ...]]
    projects: dict[Path, str]
    reserve_usd: Decimal
    session_caps: dict[str, Decimal]

    def select(self, cwd: str) -> tuple[str, License]:
        path = Path(cwd).resolve()
        matches = [root for root in self.projects if path.is_relative_to(root)]
        if not matches:
            raise ValueError("licenses.json: cwd has no project rule")
        selected = self.projects[max(matches, key=lambda root: len(root.parts))]
        return selected, self.licenses[self.sets[selected][0].license]


def object_fields(value: object, required: set[str], optional: set[str] | None = None) -> Record:
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - (optional or set()):
        raise ValueError("licenses.json: invalid fields")
    return cast(Record, value)


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("licenses.json: duplicate object name")
        result[key] = value
    return result


def named(value: object) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("licenses.json: invalid name")
    return value


def license_spec(name: str, value: object) -> License:
    spec = object_fields(value, {"harness", "kind"}, {"credential", "budget_usd", "period"})
    target, kind = spec["harness"], spec["kind"]
    if not isinstance(target, str) or not isinstance(kind, str) or kind not in LICENSE_KINDS.get(target, ()):
        raise ValueError("licenses.json: unsupported Stage 1 harness or license kind")
    source = ""
    if kind == "api_key":
        credential = object_fields(spec.get("credential"), {"env"})
        env = credential["env"]
        if not isinstance(env, str) or not ENV.fullmatch(env):
            raise ValueError("licenses.json: credential must reference an environment variable NAME")
        source = env
    elif "credential" in spec:
        raise ValueError("licenses.json: subscription credentials are deferred; use the native login")
    if kind != "api_key" and ("budget_usd" in spec or "period" in spec):
        raise ValueError("licenses.json: subscription has no dollar budget or period")
    period = parse_period(spec["period"]) if "period" in spec else None
    return License(named(name), target, kind, source, dollars(spec["budget_usd"]) if "budget_usd" in spec else None, period)


def parse_period(raw: object) -> int | datetime:
    if isinstance(raw, dict) and set(raw) == {"monthly"} and type(raw["monthly"]) is int and 1 <= raw["monthly"] <= 31:
        return raw["monthly"]
    if isinstance(raw, dict) and set(raw) == {"since"} and isinstance(raw["since"], str):
        try:
            period = datetime.fromisoformat(raw["since"])
            if period.tzinfo is None:
                raise ValueError
            return period
        except ValueError:
            raise ValueError("licenses.json: since requires an ISO8601 timestamp with timezone") from None
    raise ValueError("licenses.json: invalid period")


def dollars(value: object) -> Decimal:
    if type(value) not in (int, float, Decimal):
        raise ValueError("licenses.json: dollar amounts must be finite positive numbers")
    result = Decimal(str(value))
    if not result.is_finite() or result <= 0:
        raise ValueError("licenses.json: dollar amounts must be finite positive numbers")
    return result


def parse(value: object) -> Config:
    raw = object_fields(value, {"licenses", "sets", "projects"}, {"reserve_usd"})
    if any(not isinstance(raw[key], dict) for key in ("licenses", "sets", "projects")):
        raise ValueError("licenses.json: licenses, sets and projects must be objects")
    licenses = {named(name): license_spec(name, spec) for name, spec in cast(Record, raw["licenses"]).items()}
    sources = [item.env for item in licenses.values() if item.env]
    if len(sources) != len(set(sources)):
        raise ValueError("licenses.json: duplicate credential source")
    sets = parse_sets(cast(Record, raw["sets"]), licenses)
    caps = {
        name: dollars(spec["session_cap_usd"]) for name, spec in cast(dict[str, Record], raw["sets"]).items() if "session_cap_usd" in spec
    }
    return Config(licenses, sets, parse_projects(cast(Record, raw["projects"]), sets), dollars(raw.get("reserve_usd", 2)), caps)


def parse_step(raw: object, licenses: dict[str, License], last: bool) -> Step:
    spec = object_fields(raw, {"license"}, {"until"})
    selected = spec["license"]
    if not isinstance(selected, str) or selected not in licenses:
        raise ValueError("licenses.json: set references an unknown license")
    if "until" not in spec:
        if not last:
            raise ValueError("licenses.json: non-last step requires until")
        return Step(selected)
    until = object_fields(spec["until"], set(), {"spent_usd", "window_exhausted"})
    if len(until) != 1:
        raise ValueError("licenses.json: until requires one stop condition")
    if "window_exhausted" in until:
        if until["window_exhausted"] is not True:
            raise ValueError("licenses.json: window_exhausted must be true")
        return Step(selected, window_exhausted=True)
    lane = licenses[selected]
    if last or lane.kind != "api_key" or lane.period is None:
        raise ValueError("licenses.json: spent_usd requires a non-last API step with a period")
    return Step(selected, spent_usd=dollars(until["spent_usd"]))


def parse_sets(raw: Record, licenses: dict[str, License]) -> dict[str, tuple[Step, ...]]:
    sets: dict[str, tuple[Step, ...]] = {}
    for name, value in raw.items():
        spec = object_fields(value, {"steps"}, {"pinned", "session_cap_usd"})
        if type(spec.get("pinned", True)) is not bool:
            raise ValueError("licenses.json: pinned must be boolean")
        steps = spec["steps"]
        if not isinstance(steps, list) or not steps:
            raise ValueError("licenses.json: set requires steps")
        parsed = tuple(parse_step(step, licenses, i == len(steps) - 1) for i, step in enumerate(steps))
        if len({step.license for step in parsed}) != len(parsed):
            raise ValueError("licenses.json: duplicate license in set")
        if sum(licenses[step.license].kind == "subscription" for step in parsed) > 1:
            raise ValueError("licenses.json: multiple subscription licenses in set")
        if "session_cap_usd" in spec and any(licenses[step.license].kind != "api_key" for step in parsed):
            raise ValueError("licenses.json: subscription has no session dollar cap")
        sets[named(name)] = parsed
    return sets


def parse_projects(raw: Record, sets: dict[str, tuple[Step, ...]]) -> dict[Path, str]:
    projects: dict[Path, str] = {}
    for path, selected in raw.items():
        if not isinstance(path, str) or not Path(path).is_absolute() or ".." in Path(path).parts:
            raise ValueError("licenses.json: project paths must be absolute and unambiguous")
        try:
            root = Path(path).resolve()
        except (OSError, ValueError, RuntimeError):
            raise ValueError("licenses.json: project path cannot be resolved") from None
        if root in projects:
            raise ValueError("licenses.json: ambiguous canonical project paths")
        if not isinstance(selected, str) or selected not in sets:
            raise ValueError("licenses.json: project references an unknown set")
        projects[root] = selected
    return projects


def load(env: Mapping[str, str] | None = None) -> Config | None:
    path = config_dir("delegate", env=env) / "licenses.json"
    try:
        text = path.read_text()
    except FileNotFoundError:
        if path.is_symlink():
            raise ValueError("licenses.json: configuration is unreadable") from None
        return None
    except (OSError, UnicodeError):
        raise ValueError("licenses.json: configuration is unreadable") from None
    try:
        value = json.loads(text, object_pairs_hook=unique)
    except json.JSONDecodeError:
        raise ValueError("licenses.json: invalid JSON") from None
    try:
        return parse(value)
    except (OSError, RuntimeError):
        raise ValueError("licenses.json: project path cannot be resolved") from None


def selection(cwd: str, env: Mapping[str, str] | None = None) -> tuple[str, License] | None:
    config = load(env)
    return config.select(cwd) if config is not None else None


def stripped(env: Mapping[str, str]) -> dict[str, str]:
    config = load(env)
    sources = {item.env for item in config.licenses.values()} if config else set()
    return {key: value for key, value in env.items() if key not in sources}


def check(request: Request) -> License | None:
    config = load()
    selected = config.select(request.cwd) if config else None
    lane = config.licenses.get(request.license_name) if config else None
    if selected and config and lane and any(step.license == lane.name for step in config.sets[selected[0]]):
        selected = selected[0], lane
    current = (
        (selected[0], selected[1].name, selected[1].kind, selected[1].env, selected[1].harness)
        if selected
        else ("", "", "", "", request.harness)
    )
    if current != (request.license_set, request.license_name, request.license_kind, request.api_key_env, request.harness):
        raise ValueError("license binding changed or removed")
    return selected[1] if selected else None


def launch_env(lane: License, env: dict[str, str]) -> dict[str, str]:
    """Resolve privately and only at harness launch, from the supervisor's environment."""
    if not lane.env:
        return env
    if not os.environ.get(lane.env):
        raise ValueError("missing credential environment variable: " + lane.env)
    value = os.environ[lane.env]
    _secrets.add(value)
    return dict(env, **{lane.env: value})


def redact(text: str) -> str:
    """Remove resolved launch credentials from diagnostics and stream events."""
    for value in sorted(_secrets, key=len, reverse=True):
        text = text.replace(value, "[REDACTED]")
    return text


def safe[T](value: T) -> T:
    """Preserve record shapes while scrubbing strings before persistence."""
    if isinstance(value, str):
        return cast(T, redact(value))
    if isinstance(value, dict):
        return cast(T, {safe(key): safe(item) for key, item in value.items()})
    if isinstance(value, list):
        return cast(T, [safe(item) for item in value])
    if isinstance(value, tuple):
        return cast(T, tuple(safe(item) for item in value))
    return value
