"""Orchestrator context stays small: the actual MCP tool definitions are the only instructions."""

import json
import unittest
from pathlib import Path

import hermetic  # noqa: F401

from delegate.server import Server

ROOT = Path(__file__).resolve().parents[1]


class TokenBudget(unittest.TestCase):
    def test_tools_fit_the_recorded_budget(self):
        tools = json.dumps(Server().handle({"method": "tools/list"}), separators=(",", ":"))
        budget = json.loads((ROOT / "tests/token_budget.json").read_text())["tools"]
        self.assertLessEqual(len(tools), budget["chars"]["max"], "tools")
        self.assertLessEqual(len(tools) / 4, budget["tokens_estimate"]["max"], "tools")
