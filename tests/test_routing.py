"""Fixed IDs, local order and readiness; no installed CLIs or credentials."""

import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import hermetic  # noqa: F401
from app_dirs import config_dir
from rebuild.network_cases import install_fake_claude

from delegate import harnesses, routing
from delegate.server import run_request


class Routing(unittest.TestCase):
    def preferences(self, value):
        path = config_dir("delegate") / "preferences.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_defaults_and_verified_model_ids(self):
        self.assertEqual(routing.order(), ("codex", "deepseek", "grok", "claude"))
        self.assertEqual(routing.suggestion("scout", "codex"), ("codex", "gpt-6-luna", "low"))
        self.assertEqual(routing.suggestion("implement", "claude"), ("claude", "claude-sonnet-5-5", "medium"))
        self.assertEqual(routing.suggestion("design", "claude"), ("claude", "claude-opus-5-5", "high"))
        self.assertEqual(routing.suggestion("review", "deepseek")[1:], ("opencode/deepseek-v4.1-flash-free", "high"))
        self.assertEqual(routing.suggestion("review", "grok")[1], "xai/grok-4.7")
        self.assertEqual(routing.suggestion("implement", "opencode")[1], "")

    def test_local_order_is_exact_and_never_written_by_selection(self):
        self.preferences({"order": ["grok", "codex"]})
        with patch("delegate.harnesses.ready", return_value=(True, "", "/fake")):
            self.assertEqual(routing.select("review"), ("grok", "codex"))
        for value in (
            {"order": ["codex", "codex"]},
            {"order": ["invented"]},
            {"order": []},
            {"order": ["codex"], "model": "x"},
            {"order": "codex"},
            [],
        ):
            self.preferences(value)
            with self.assertRaises(ValueError):
                routing.order()

    def test_only_ready_harnesses_count_and_unknown_login_is_not_ready(self):
        with patch("delegate.harnesses.ready", side_effect=lambda n, m, e: (n == "grok", "unavailable", "/fake")):
            self.assertEqual(routing.select("scout"), ("grok",))
        with (
            patch("delegate.harnesses.ready", return_value=(False, "unavailable", "")),
            self.assertRaisesRegex(ValueError, "no ready harness"),
        ):
            routing.select("review")
        with patch("delegate.harnesses.make") as make, patch("delegate.harnesses.find"):
            make.return_value.login_probe.return_value = (None, "unknown")
            self.assertFalse(harnesses.ready("codex", "", dict(os.environ))[0])

    def test_free_model_and_sandbox_fail_closed(self):
        fake = MagicMock()
        fake.find_exe.return_value = "/opencode"
        fake.login_probe.return_value = (True, "")
        fake.supported.return_value = True
        fake.free_model_ok.return_value = False
        with patch("delegate.harnesses.make", return_value=fake), patch("delegate.harnesses.preflight", return_value=None):
            self.assertFalse(harnesses.ready("deepseek", "opencode/deepseek-v4.1-flash-free", {})[0])
            fake.free_model_ok.return_value = True
            self.assertTrue(harnesses.ready("deepseek", "opencode/deepseek-v4.1-flash-free", {})[0])
            fake.supported.return_value = False
            self.assertFalse(harnesses.ready("grok", "xai/grok-4.7", {})[0])

    def test_request_modes_and_write_policy(self):
        with patch("delegate.routing.select", return_value=("codex", "grok")):
            request = run_request({"role": "implement"}, ".")
            self.assertEqual(request.fallback, ("grok",))
            self.assertTrue(request.write)
            self.assertEqual(request.model, "gpt-6.1-sol")
            self.assertFalse(run_request({"role": "review"}, ".").write)
        with patch("delegate.harnesses.ready", return_value=(True, "", "/bin/x")):
            named = run_request({"role": "review", "model": " Sol "}, ".")
            self.assertEqual(
                (named.harness, named.model, named.effort, named.fallback, named.requested), ("codex", "gpt-6.1-sol", "high", (), "Sol")
            )
            self.assertEqual(run_request({"role": "scout", "model": "claude:fixture"}, ".").model, "fixture")
            self.assertEqual(run_request({"role": "scout", "model": "claude-opus-5-5"}, ".").harness, "claude")
        with (
            patch("delegate.harnesses.ready", return_value=(False, "not logged in", "")),
            self.assertRaisesRegex(ValueError, "Luna unavailable: not logged in"),
        ):
            run_request({"role": "scout", "model": "Luna"}, ".")
        with self.assertRaisesRegex(ValueError, "unknown model 'gpt-9'; use sol, luna, astra"):
            run_request({"role": "scout", "model": "gpt-9"}, ".")
        self.assertEqual(routing.resolve("FABLE"), ("claude", "fable"))
        self.assertEqual(routing.resolve("Opus"), ("claude", "claude-opus-5-5"))

    def test_real_stdio_fixture_passes_readiness_and_still_runs_its_scenario(self):
        home = Path.home()
        binary = install_fake_claude(home)
        env = dict(os.environ, PATH=str(binary.parent))
        ready, why, exe = harnesses.ready("claude", "fixture", env)
        self.assertTrue(ready, why)
        self.assertEqual(exe, str(binary))
        install_fake_claude(home, scenario="normal")
        run = subprocess.run(
            [exe, "-p", "--model", "fixture"], env=env, input="fake task", capture_output=True, text=True, timeout=5, check=True
        )
        rows = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual(rows[0]["message"]["content"][0]["type"], "tool_use")
        self.assertEqual(rows[-1]["type"], "result")
        self.assertEqual(rows[-1]["result"], "fake answer")
