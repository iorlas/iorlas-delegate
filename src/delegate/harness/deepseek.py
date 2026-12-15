"""Deepseek provider profile."""

import any_agent as agent

from .opencode import profiled

ADAPTER = profiled("deepseek", agent.Profile(providers=("opencode",), own_data=True, price="free"))
