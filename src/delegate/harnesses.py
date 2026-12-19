"""Discovered harness adapters, readiness and protection metadata."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

import any_agent as agent
from any_agent.readiness import Readiness, readiness

from .discovery import modules
from .lanes import PRESENCE, login_env

if TYPE_CHECKING:
    from .registry import Request

type QuotaReader = Callable[[Mapping[str, str]], tuple[agent.QuotaReading, ...]]


def no_quota_reader() -> QuotaReader | None:
    return None


class Extras(TypedDict, total=False):
    access_policy: agent.AccessPolicy
    read_roots: tuple[str, ...]


def no_options(request: Request) -> Extras:
    return {}


@dataclass(frozen=True)
class Filters:
    record_block: Callable[[str, str], None]
    secret_hit: Callable[[str | None], str | None]
    foreign_process: Callable[[str], str | None]
    secret_path: Callable[[str, str], str | None]
    problem: Callable[[agent.policy_hook.HookCall, bool, bool], agent.Outcome | None]


@dataclass(frozen=True)
class Adapter:
    cli: type[agent.Harness]
    profile: agent.Profile | None
    models: dict[str, tuple[str, str, str]]
    modes: tuple[str, ...]
    factory: Callable[[Mapping[str, str], Path | None], agent.Harness]
    options: Callable[[Request], Extras] = no_options
    read_sandbox: str = "read-only"
    write_sandbox: str = "workspace-write"
    sandbox_modes: Mapping[str, str] = field(default_factory=dict)
    unverified: bool = False
    root_prefix: str = ""
    config_dirs: tuple[str, ...] = ()
    auth_files: tuple[str, ...] = ()
    instruction_files: tuple[str, ...] = ()
    redact_formats: tuple[str, ...] = ()
    hook_flag: str = ""
    hook: Callable[[Filters], int] | None = None
    quota_reader: Callable[[], QuotaReader | None] = no_quota_reader
    quota_sources: tuple[str, ...] = ()

    def make(self, env: Mapping[str, str], root: Path | None = None) -> agent.Harness:
        return self.factory(env, root)

    def ready(
        self, model: str, env: dict[str, str], *, auth: str = "", api_key_env: str = "", login_dir: str = ""
    ) -> tuple[bool, str, Readiness]:
        env = login_env(self.cli.kind, login_dir, env)
        if auth == "api_key":
            env[api_key_env] = PRESENCE  # Shelf's API readiness checks presence only; probes never get a real key
        if auth:
            evidence = readiness(self.make(env), env, model=model, auth=auth, api_key_env=api_key_env)
        else:
            evidence = readiness(self.make(env), env, model=model)
        if evidence.state == "ready":
            return True, "", evidence
        if self.unverified and evidence.state == "unverified":
            return True, "provider login unverified: " + evidence.reason, evidence
        return False, evidence.reason, evidence

    def access(self, write: bool, mode: str) -> tuple[str, str]:
        mode = mode or self.modes[0]
        sandbox = self.sandbox_modes.get(mode, mode) if write and self.sandbox_modes else self.write_sandbox if write else self.read_sandbox
        if self.sandbox_modes and sandbox not in (self.read_sandbox, *self.sandbox_modes.values()):
            raise ValueError("unsupported sandbox mode: " + mode)
        return sandbox, sandbox if self.sandbox_modes else self.modes[0]


def aggregate(field: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value for adapter in ADAPTERS.values() for value in getattr(adapter, field)))


ADAPTERS: dict[str, Adapter] = {module.__name__.rsplit(".", 1)[-1]: module.ADAPTER for module in modules("delegate.harness")}
CONFIG_DIRS = aggregate("config_dirs")
AUTH_FILE_RE = "|".join(aggregate("auth_files"))
INSTRUCTION_FILES = tuple(sorted(aggregate("instruction_files")))
REDACT_FORMATS = "|".join(aggregate("redact_formats"))
