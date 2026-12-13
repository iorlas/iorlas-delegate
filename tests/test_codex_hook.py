"""Delegate decisions against any-agent 0.30.0's captured Codex hook payloads."""

import io
import json
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401

from delegate import policy, routing
from delegate.process import invoke
from delegate.registry import Request

FIXTURES = Path(__file__).parent / "fixtures/codex_hooks"


def payload(command: str | None, tool: str = "Bash", **extra: object) -> str:
    return json.dumps({"hook_event_name": "PreToolUse", "cwd": "/work", "tool_name": tool, "tool_input": {"command": command}, **extra})


class CodexHook(unittest.TestCase):
    def entry(self, raw: str, read_only: bool = True) -> subprocess.CompletedProcess[str]:
        return invoke(
            subprocess.run,
            [sys.executable, policy.__file__, "--codex", *(["--read-only"] if read_only else [])],
            input=raw,
            text=True,
            capture_output=True,
        )

    def test_captured_payloads_deny_with_zero_exit(self):
        for fixture in FIXTURES.glob("*.json"):
            with self.subTest(fixture=fixture.name):
                result = self.entry(fixture.read_text())
                self.assertEqual(result.returncode, 0, result.stderr)
                decision = json.loads(result.stdout)["hookSpecificOutput"]
                self.assertEqual(decision["permissionDecision"], "deny")
                self.assertEqual(decision["hookEventName"], "PreToolUse")
                self.assertTrue(decision["permissionDecisionReason"])

    def test_only_proven_writes_block(self):
        for command in ("rg foo .", "git log -1", "python3 -c 'print(42)'", "node -v"):
            self.assertIsNone(policy.codex_problem(payload(command), True))
        for command in ("touch x", "echo a > x", "git commit -m x", "kill 123", "python3 -V; touch x"):
            self.assertIsNotNone(policy.codex_problem(payload(command), True))
        self.assertEqual(self.entry(payload("python3 -c 'print(42)' ")).stdout, "")

    def test_build_keeps_shared_rules_and_permits_project_writes(self):
        for command in ("touch x", "echo a > x"):
            self.assertIsNone(policy.codex_problem(payload(command), False))
        for command in ("git commit -m x", "kill 123", "cat " + "/work/" + ".e" + "nv"):
            self.assertIsNotNone(policy.codex_problem(payload(command), False))
        for fixture in FIXTURES.glob("*patch.json"):
            self.assertIsNone(policy.codex_problem(fixture.read_text(), False))
        for operation in ("Add File", "Update File", "Delete File", "Move to"):
            raw = payload(f"*** Begin Patch\n*** {operation}: /work/" + ".e" + "nv\n*** End Patch", "apply_patch")
            self.assertIsNotNone(policy.codex_problem(raw, False))

    def test_failures_exit_nonzero(self):
        for raw in ("{", "[]", "{}", payload(None), payload("patch", "apply_patch", tool_target_is_remote=True)):
            result = self.entry(raw)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
        with (
            patch.object(sys, "stdin", io.StringIO(payload("ls"))),
            patch.object(sys, "argv", ["hook", "--codex"]),
            patch("delegate.policy.hook_input", side_effect=RuntimeError("broken")),
        ):
            self.assertNotEqual(policy.codex_main(), 0)

    def test_roles_and_resumes_keep_hook_and_sandbox(self):
        for role in routing.ROLES:
            request = routing.apply(Request("", "", "", str(Path.home()), "", role=role), routing.CATALOG["sol"])
            for resume in (None, "saved"):
                current = replace(request, resume=resume)
                extras = policy.inputs(current)
                access = extras["access_policy"]
                self.assertIsInstance(access, agent.CodexAccess)
                if not (isinstance(access, agent.CodexAccess)):
                    raise AssertionError
                hook = access.policy_hook
                if hook is None:
                    raise AssertionError
                self.assertEqual(hook.on_failure, "block")
                self.assertEqual(hook.command[:3], (sys.executable, str(Path(policy.__file__).resolve()), "--codex"))
                self.assertEqual("--read-only" in hook.command, role != "build")
                self.assertEqual(access.sandbox, "danger-full-access" if role == "build" else "read-only")
                harness = agent.CodexHarness(env={})
                try:
                    spec = harness.launch_spec(
                        agent.LaunchInputs(
                            exe="codex",
                            cwd=current.cwd,
                            model="",
                            effort="",
                            prompt="brief",
                            env={},
                            resume=resume,
                            access_policy=extras.get("access_policy"),
                            access=extras.get("access", []),
                            settings=extras.get("settings", ""),
                        )
                    )
                    self.assertIn("features.hooks=true", spec.argv)
                    self.assertIn('onFailure="block"', " ".join(spec.argv))
                finally:
                    harness.cleanup()
