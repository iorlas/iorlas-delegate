"""Grok provider profile."""

import any_agent as agent

from .opencode import profiled

ADAPTER = profiled("grok", agent.Profile(providers=("xai",), auth_key="xai"))
