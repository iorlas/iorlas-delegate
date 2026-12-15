"""Zai provider profile."""

import any_agent as agent

from .opencode import profiled

ADAPTER = profiled("zai", agent.Profile(providers=("zai-coding-plan",), price="unknown", auth_key="zai-coding-plan", need_key=True))
