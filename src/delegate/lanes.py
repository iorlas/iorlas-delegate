"""Machine-owned, exclusive Claude lane bindings. No credential values are stored."""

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
from child_env import scrub

from .catalog import LANE_KINDS, LOGIN_DIR_ENV, TRAINING_VALUES
from .records import Record

if TYPE_CHECKING:
    pass

NAME = re.compile(r"[A-Za-z0-9_-]{1,160}")
ENV = re.compile(r"[A-Z_][A-Z0-9_]*")
PRESENCE = "delegate-readiness-presence-check"
_secrets: set[str] = set()  # Only values resolved for this finite supervisor's own launches.


@dataclass(frozen=True)
class Lane:
    name: str
    harness: str
    kind: str
    env: str = ""
    budget_usd: Decimal | None = None
    period: int | datetime | None = None
    login_dir: str = ""
    training: str = "unknown"


@dataclass(frozen=True)
class Step:
    lane: str
    spent_usd: Decimal | None = None
    window_exhausted: bool = False


@dataclass(frozen=True)
class Config:
    lanes: dict[str, Lane]
    routes: dict[str, tuple[Step, ...]]
    reserve_usd: Decimal
    session_caps: dict[str, Decimal]

    def binding(self, name: str) -> tuple[str, Lane]:
        return name, self.lanes[self.routes[name][0].lane]


def object_fields(value: object, required: set[str], optional: set[str] | None = None) -> Record:
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - (optional or set()):
        raise ValueError("lanes.json: invalid fields")
    return cast(Record, value)


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("lanes.json: duplicate object name")
        result[key] = value
    return result


def named(value: object) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("lanes.json: invalid name")
    return value


def lane_spec(name: str, value: object) -> Lane:
    spec = object_fields(value, {"harness", "kind"}, {"credential", "budget_usd", "period", "login_dir", "training"})
    target, kind = spec["harness"], spec["kind"]
    if not isinstance(target, str) or not isinstance(kind, str) or kind not in LANE_KINDS.get(target, ()):
        raise ValueError("lanes.json: unsupported Stage 1 harness or lane kind")
    source = ""
    if kind == "api_key":
        credential = object_fields(spec.get("credential"), {"env"})
        env = credential["env"]
        if not isinstance(env, str) or not ENV.fullmatch(env):
            raise ValueError("lanes.json: credential must reference an environment variable NAME")
        source = env
    elif "credential" in spec:
        raise ValueError("lanes.json: subscription credentials are deferred; use the native login")
    if kind != "api_key" and ("budget_usd" in spec or "period" in spec):
        raise ValueError("lanes.json: subscription has no dollar budget or period")
    period = parse_period(spec["period"]) if "period" in spec else None
    directory = login_directory(name, kind, spec["login_dir"]) if "login_dir" in spec else ""
    training = spec.get("training", "unknown")
    if not isinstance(training, str) or training not in TRAINING_VALUES:
        raise ValueError("lanes.json: training must be no, yes or unknown")
    return Lane(
        named(name), target, kind, source, dollars(spec["budget_usd"]) if "budget_usd" in spec else None, period, directory, training
    )


def login_directory(name: str, kind: str, raw: object) -> str:
    if (
        kind != "subscription"
        or not isinstance(raw, str)
        or "\x00" in raw
        or "~" in raw
        or not Path(raw).is_absolute()
        or ".." in Path(raw).parts
    ):
        raise ValueError(f"lane {name}: invalid login folder")
    try:
        return str(Path(raw).resolve())
    except (OSError, ValueError, RuntimeError):
        raise ValueError(f"lane {name}: login folder cannot be resolved") from None


def check_login_folder(lane: Lane) -> None:
    try:
        missing = bool(lane.login_dir) and not Path(lane.login_dir).is_dir()
    except OSError:
        missing = True
    if missing:
        raise ValueError(f"lane {lane.name}: login folder missing")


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
            raise ValueError("lanes.json: since requires an ISO8601 timestamp with timezone") from None
    raise ValueError("lanes.json: invalid period")


def dollars(value: object) -> Decimal:
    if type(value) not in (int, float, Decimal):
        raise ValueError("lanes.json: dollar amounts must be finite positive numbers")
    result = Decimal(str(value))
    if not result.is_finite() or result <= 0:
        raise ValueError("lanes.json: dollar amounts must be finite positive numbers")
    return result


def parse(value: object) -> Config:
    raw = object_fields(value, {"lanes", "routes"}, {"reserve_usd"})
    if any(not isinstance(raw[key], dict) for key in ("lanes", "routes")):
        raise ValueError("lanes.json: lanes and routes must be objects")
    lanes = {named(name): lane_spec(name, spec) for name, spec in cast(Record, raw["lanes"]).items()}
    sources = [item.env for item in lanes.values() if item.env]
    if len(sources) != len(set(sources)):
        raise ValueError("lanes.json: duplicate credential source")
    folders: set[str] = set()
    for lane in lanes.values():
        if lane.login_dir in folders:
            raise ValueError(f"lane {lane.name}: duplicate login folder")
        if lane.login_dir:
            folders.add(lane.login_dir)
    routes = parse_routes(cast(Record, raw["routes"]), lanes)
    caps = {
        name: dollars(spec["session_cap_usd"]) for name, spec in cast(dict[str, Record], raw["routes"]).items() if "session_cap_usd" in spec
    }
    return Config(lanes, routes, dollars(raw.get("reserve_usd", 2)), caps)


def parse_step(raw: object, lanes: dict[str, Lane], last: bool) -> Step:
    spec = object_fields(raw, {"lane"}, {"until"})
    selected = spec["lane"]
    if not isinstance(selected, str) or selected not in lanes:
        raise ValueError("lanes.json: route references an unknown lane")
    if "until" not in spec:
        if not last:
            raise ValueError("lanes.json: non-last step requires until")
        return Step(selected)
    until = object_fields(spec["until"], set(), {"spent_usd", "window_exhausted"})
    if len(until) != 1:
        raise ValueError("lanes.json: until requires one stop condition")
    if "window_exhausted" in until:
        if until["window_exhausted"] is not True:
            raise ValueError("lanes.json: window_exhausted must be true")
        return Step(selected, window_exhausted=True)
    lane = lanes[selected]
    if last or lane.kind != "api_key" or lane.period is None:
        raise ValueError("lanes.json: spent_usd requires a non-last API step with a period")
    return Step(selected, spent_usd=dollars(until["spent_usd"]))


def parse_routes(raw: Record, lanes: dict[str, Lane]) -> dict[str, tuple[Step, ...]]:
    routes: dict[str, tuple[Step, ...]] = {}
    for name, value in raw.items():
        spec = object_fields(value, {"steps"}, {"pinned", "session_cap_usd"})
        if type(spec.get("pinned", True)) is not bool:
            raise ValueError("lanes.json: pinned must be boolean")
        steps = spec["steps"]
        if not isinstance(steps, list) or not steps:
            raise ValueError("lanes.json: route requires steps")
        parsed = tuple(parse_step(step, lanes, i == len(steps) - 1) for i, step in enumerate(steps))
        if len({step.lane for step in parsed}) != len(parsed):
            raise ValueError("lanes.json: duplicate lane in route")
        if sum(lanes[step.lane].kind == "subscription" for step in parsed) > 1:
            raise ValueError("lanes.json: multiple subscription lanes in route")
        if "session_cap_usd" in spec and any(lanes[step.lane].kind != "api_key" for step in parsed):
            raise ValueError("lanes.json: subscription has no session dollar cap")
        routes[named(name)] = parsed
    return routes


def read_config(name: str, env: Mapping[str, str] | None = None) -> object:
    path = config_dir("delegate", env=env) / name
    try:
        text = path.read_text()
    except FileNotFoundError:
        if path.is_symlink():
            raise ValueError(name + ": configuration is unreadable") from None
        return None
    except (OSError, UnicodeError):
        raise ValueError(name + ": configuration is unreadable") from None
    try:
        value = json.loads(text, object_pairs_hook=unique)
    except json.JSONDecodeError:
        raise ValueError(name + ": invalid JSON") from None
    if not isinstance(value, dict):
        raise ValueError(name + ": invalid fields")
    return value


def load(env: Mapping[str, str] | None = None) -> Config | None:
    value = read_config("lanes.json", env)
    return parse(value) if value is not None else None


def stripped(env: Mapping[str, str]) -> dict[str, str]:
    config = load(env)
    sources = {item.env for item in config.lanes.values()} if config else set()
    return {key: value for key, value in env.items() if key not in sources}


def launch_env(lane: Lane, env: dict[str, str]) -> dict[str, str]:
    """Resolve privately and only at harness launch, from the supervisor's environment."""
    env = login_env(lane.harness, lane.login_dir, env)
    if not lane.env:
        return env
    if not os.environ.get(lane.env):
        raise ValueError("missing credential environment variable: " + lane.env)
    value = os.environ[lane.env]
    _secrets.add(value)
    return dict(env, **{lane.env: value})


def login_env(harness: str, directory: str, env: Mapping[str, str]) -> dict[str, str]:
    """Scrub first, then select exactly the configured login (or the native default)."""
    child = scrub(stripped(env), keep=("DELEGATE_POLICY_*",))
    variable = LOGIN_DIR_ENV.get(harness, "")
    if variable:
        child.pop(variable, None)
        if directory:
            child[variable] = directory
    return child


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
