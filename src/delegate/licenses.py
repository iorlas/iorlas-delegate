"""Machine-owned, exclusive Claude license bindings. No credential values are stored."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Config:
    licenses: dict[str, License]
    sets: dict[str, str]
    projects: dict[Path, str]

    def select(self, cwd: str) -> tuple[str, License]:
        path = Path(cwd).resolve()
        matches = [root for root in self.projects if path.is_relative_to(root)]
        if not matches:
            raise ValueError("licenses.json: cwd has no project rule")
        selected = self.projects[max(matches, key=lambda root: len(root.parts))]
        return selected, self.licenses[self.sets[selected]]


def object_fields(value: object, required: set[str], optional: set[str] | None = None) -> Record:
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - (optional or set()):
        raise ValueError("licenses.json: invalid fields; only Stage 1 fields are supported")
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
    spec = object_fields(value, {"harness", "kind"}, {"credential"})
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
    return License(named(name), target, kind, source)


def parse(value: object) -> Config:
    raw = object_fields(value, {"licenses", "sets", "projects"})
    if any(not isinstance(raw[key], dict) for key in raw):
        raise ValueError("licenses.json: licenses, sets and projects must be objects")
    licenses = {named(name): license_spec(name, spec) for name, spec in cast(Record, raw["licenses"]).items()}
    sources = [item.env for item in licenses.values() if item.env]
    if len(sources) != len(set(sources)):
        raise ValueError("licenses.json: duplicate credential source")
    sets = parse_sets(cast(Record, raw["sets"]), licenses)
    return Config(licenses, sets, parse_projects(cast(Record, raw["projects"]), sets))


def parse_sets(raw: Record, licenses: dict[str, License]) -> dict[str, str]:
    sets: dict[str, str] = {}
    for name, value in raw.items():
        spec = object_fields(value, {"steps"}, {"pinned"})
        if type(spec.get("pinned", True)) is not bool:
            raise ValueError("licenses.json: pinned must be boolean")
        steps = spec["steps"]
        if not isinstance(steps, list) or len(steps) != 1:
            raise ValueError("licenses.json: Stage 1 requires exactly one step")
        selected = object_fields(steps[0], {"license"})["license"]
        if not isinstance(selected, str) or selected not in licenses:
            raise ValueError("licenses.json: set references an unknown license")
        sets[named(name)] = selected
    return sets


def parse_projects(raw: Record, sets: dict[str, str]) -> dict[Path, str]:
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
    selected = selection(request.cwd)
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
