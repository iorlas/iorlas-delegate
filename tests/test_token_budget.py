"""Orchestrator context stays small: the actual MCP tool definitions are the only instructions."""

import hashlib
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

    def test_wire_contract_is_byte_identical(self):
        tools = json.dumps(Server().handle({"method": "tools/list"}), separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(tools).hexdigest(), "11cdbff98c09f5aaa065aa74561c72fe9a1b714640b75fd670c43bb46aeebdb4")
