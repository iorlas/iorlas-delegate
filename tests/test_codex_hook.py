"""Delegate decisions against any-agent 0.30.0's captured Codex hook payloads."""

import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401

from delegate import policy, routing
from delegate.harness import claude, codex
from delegate.process import invoke
from delegate.registry import Request

FIXTURES = Path(__file__).parent / "fixtures/codex_hooks"


def payload(command: str | None, tool: str = "Bash", **extra: object) -> str:
    return json.dumps({"hook_event_name": "PreToolUse", "cwd": "/work", "tool_name": tool, "tool_input": {"command": command}, **extra})


class CodexHook(unittest.TestCase):
    def test_policy_hooks_allow_loaded_machine_startup(self):
        for adapter in (claude, codex):
            for write in (False, True):
                for resume in (None, "saved"):
                    with self.subTest(adapter=adapter.__name__, write=write, resume=resume):
                        request = Request("", "", "", str(Path.home()), "brief", write=write, resume=resume, sandbox="read-only")
                        access = adapter.options(request)["access_policy"]
                        if not isinstance(access, (agent.ClaudeAccess, agent.CodexAccess)):
                            raise AssertionError("native access policy required")
                        hook = access.policy_hook
                        self.assertIsNotNone(hook)
                        if hook is None:
                            raise AssertionError
                        self.assertEqual(hook.timeout, 60)
                        self.assertEqual(hook.on_failure, "block")

    def entry(self, raw: str, read_only: bool = True) -> subprocess.CompletedProcess[str]:
        output, errors = io.StringIO(), io.StringIO()
        argv = [sys.executable, policy.__file__, "--codex", *(["--read-only"] if read_only else [])]
        with (
            patch.object(sys, "stdin", io.StringIO(raw)),
            patch.object(sys, "argv", argv),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            status = codex.hook_main(policy.FILTERS)
        return subprocess.CompletedProcess(argv, status, output.getvalue(), errors.getvalue())

    def test_script_entrypoint_matches_hook(self):
        raw = next(FIXTURES.glob("*.json")).read_text()
        result = invoke(
            subprocess.run,
            [sys.executable, policy.__file__, "--codex", "--read-only"],
            input=raw,
            text=True,
            capture_output=True,
        )
        expected = self.entry(raw)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (expected.returncode, expected.stdout, expected.stderr))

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
            self.assertIsNone(codex.hook_problem(payload(command), True, policy.FILTERS))
        for command in ("touch x", "echo a > x", "git commit -m x", "kill 123", "python3 -V; touch x"):
            self.assertIsNotNone(codex.hook_problem(payload(command), True, policy.FILTERS))
        self.assertEqual(self.entry(payload("python3 -c 'print(42)' ")).stdout, "")

    def test_build_keeps_shared_rules_and_permits_project_writes(self):
        for command in ("touch x", "echo a > x"):
            self.assertIsNone(codex.hook_problem(payload(command), False, policy.FILTERS))
        for command in ("git commit -m x", "kill 123", "cat " + "/work/" + ".e" + "nv"):
            self.assertIsNotNone(codex.hook_problem(payload(command), False, policy.FILTERS))
        for fixture in FIXTURES.glob("*patch.json"):
            self.assertIsNone(codex.hook_problem(fixture.read_text(), False, policy.FILTERS))
        for operation in ("Add File", "Update File", "Delete File", "Move to"):
            raw = payload(f"*** Begin Patch\n*** {operation}: /work/" + ".e" + "nv\n*** End Patch", "apply_patch")
            self.assertIsNotNone(codex.hook_problem(raw, False, policy.FILTERS))

    def test_failures_exit_nonzero(self):
        for raw in ("{", "[]", "{}", payload(None), payload("patch", "apply_patch", tool_target_is_remote=True)):
            result = self.entry(raw)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
        with (
            patch.object(sys, "stdin", io.StringIO(payload("ls"))),
            patch.object(sys, "argv", ["hook", "--codex"]),
            patch("delegate.harness.codex.hook_input", side_effect=RuntimeError("broken")),
        ):
            self.assertNotEqual(codex.hook_main(policy.FILTERS), 0)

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
                        )
                    )
                    self.assertIn("features.hooks=true", spec.argv)
                    self.assertIn('onFailure="block"', " ".join(spec.argv))
                finally:
                    harness.cleanup()
