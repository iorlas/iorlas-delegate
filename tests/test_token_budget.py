"""Orchestrator context stays small: skill text and the actual MCP tool definitions."""

import json
import unittest
from pathlib import Path

import hermetic  # noqa: F401

from delegate.server import Server

ROOT = Path(__file__).resolve().parents[1]


class TokenBudget(unittest.TestCase):
    def test_skill_and_tools_fit_the_recorded_budgets(self):
        skill = (ROOT / "skills/delegate/SKILL.md").read_text()
        front, body = skill.split("---", 2)[1:]
        description = next(line.partition(":")[2].strip() for line in front.splitlines() if line.startswith("description:"))
        tools = json.dumps(Server().handle({"method": "tools/list"}), separators=(",", ":"))
        actual = {"description": description, "body": body, "tools": tools}
        budget = json.loads((ROOT / "tests/token_budget.json").read_text())
        for name, text in actual.items():
            self.assertLessEqual(len(text), budget[name]["chars"]["max"], name)
            self.assertLessEqual(len(text) / 4, budget[name]["tokens_estimate"]["max"], name)
        self.assertLessEqual(len(skill.splitlines()), 15)
