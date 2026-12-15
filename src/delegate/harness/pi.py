"""Pi adapter."""

from __future__ import annotations

from typing import TYPE_CHECKING

import any_agent as agent

from delegate.catalog import MODELS
from delegate.harnesses import Adapter, Extras

if TYPE_CHECKING:
    from delegate.registry import Request


def options(request: Request) -> Extras:
    return {"access_policy": agent.PiAccess(trust_project=False)}


ADAPTER = Adapter(
    agent.PiHarness,
    None,
    MODELS["pi"],
    ("open",),
    lambda env, root: agent.PiHarness(env=env),
    options=options,
    read_sandbox="",
    write_sandbox="",
    unverified=True,
)
