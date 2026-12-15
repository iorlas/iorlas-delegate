"""Opencode adapter."""

from __future__ import annotations

from dataclasses import replace

import any_agent as agent

from delegate.catalog import MODELS
from delegate.harnesses import Adapter

PROFILE = agent.Profile()


ADAPTER = Adapter(
    agent.OpenCodeHarness,
    PROFILE,
    MODELS["opencode"],
    ("sandboxed",),
    lambda env, root: agent.OpenCodeHarness(PROFILE, root=root, env=env),
    root_prefix="opencode-",
    config_dirs=(".opencode",),
    redact_formats=(r"hf_[A-Za-z0-9]{16,}",),
)


def profiled(name: str, profile: agent.Profile) -> Adapter:
    return replace(
        ADAPTER, models=MODELS[name], profile=profile, factory=lambda env, root: agent.OpenCodeHarness(profile, root=root, env=env)
    )
