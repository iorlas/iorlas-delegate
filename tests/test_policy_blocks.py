"""Refusal receipt transport, bounds and conservative command identity."""

import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401

from delegate import evidence, policy, policy_blocks
from delegate.harness import codex


class PolicyBlocks(unittest.TestCase):
    def test_codex_receipt_is_private_bounded_redacted_and_scoped(self):
        path = Path.home() / "policy-blocks.jsonl"
        raw = json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_use_id": "call",
                "tool_input": {"command": "rm file # password=synthetic-value " + "x" * 400},
            }
        )
        with (
            patch.dict(os.environ, DELEGATE_POLICY_BLOCKS=str(path), DELEGATE_POLICY_ATTEMPT="one"),
            patch.object(sys, "stdin", io.StringIO(raw)),
            patch.object(sys, "argv", ["hook", "--codex", "--read-only"]),
            patch.object(sys, "stdout", io.StringIO()) as output,
        ):
            self.assertEqual(codex.hook_main(policy.FILTERS), 0)
            self.assertEqual(json.loads(output.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny")
        rows = policy_blocks.read(path)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("synthetic-value", path.read_text())
        self.assertEqual(len(str(rows[0]["command"])), 120)
        self.assertEqual(rows[0]["rule"], "read_only")
        self.assertIsInstance(rows[0]["at"], float)
        command = {"k": "command", "s": "finished", "at": 0, "t": "rm file", "reason": "failed", "id": "one:call"}
        self.assertEqual(evidence.problems([command], blocks=rows), policy_blocks.summary(rows))
        for ident in ("two:call", "one:other", None):
            self.assertIn("1 of 1 commands failed", evidence.problems([command | {"id": ident}], blocks=rows))
        with path.open("a") as stream:
            stream.write('garbage\n{}\n{"command":"torn')
        self.assertEqual(policy_blocks.read(path), rows)
        self.assertEqual(policy_blocks.read(path.with_name("absent")), [])
        many = [{"command": "x" * 120 + str(i)} for i in range(30)]
        self.assertLessEqual(len(policy_blocks.summary(many)[0]), 140)

    def test_receipt_write_failure_preserves_denial(self):
        raw = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "rm file"}})
        with (
            patch.dict(os.environ, DELEGATE_POLICY_BLOCKS=str(Path.home() / "missing" / "blocks")),
            patch.object(sys, "stdin", io.StringIO(raw)),
            patch.object(sys, "argv", ["hook", "--read-only"]),
            patch.object(sys, "stderr", io.StringIO()) as output,
        ):
            self.assertEqual(policy.main(), 0)
            self.assertIn("policy refusal receipt failed: FileNotFoundError", output.getvalue())
