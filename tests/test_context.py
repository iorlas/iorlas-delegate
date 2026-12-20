"""Context configuration and the final child environment, with synthetic homes and launchers."""

import json
import os
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from app_dirs import config_dir
from sessions import session_record

from delegate import harnesses, routing, server, worker
from delegate.environment import worker_env
from delegate.lanes import Lane
from delegate.process import invoke
from delegate.registry import Request

WINDOW = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"


class Context(unittest.TestCase):
    def config(self, value: object):
        path = config_dir("delegate") / "models.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"context": value}))

    def cap(self, model: str = "sonnet"):
        return routing.settings()[4].resolve(*routing.resolve(model))

    def test_inherit_and_precedence(self):
        self.assertIsNone(self.cap())
        self.config({})
        self.assertIsNone(self.cap())
        self.config({"default": "1M"})
        self.assertEqual(self.cap(), 1_000_000)
        self.config({"default": "1M", "harness": {"claude": "250k"}, "model": {"sonnet": 100000}})
        self.assertEqual(self.cap(), 100000)
        self.assertEqual(self.cap("haiku"), 250000)
        self.assertIsNone(self.cap("sol"))
        self.config({"model": {"claude:custom": "300K", "claude-haiku-5-5": "2m"}})
        self.assertEqual(self.cap("claude:custom"), 300000)
        self.assertEqual(self.cap("haiku"), 2_000_000)
        self.assertIsNone(self.cap())

    def test_invalid_shapes_names_and_values(self):
        cases: list[tuple[object, str]] = [
            ([], "context must contain only"),
            ({"typo": 1}, "context must contain only"),
            ({"harness": []}, "harness must be an object"),
            ({"model": []}, "model must be an object"),
            ({"harness": {"typo": "250k"}}, "unsupported harness: typo"),
            ({"harness": {"pi": "250k"}}, "unsupported harness: pi"),
            ({"model": {"typo": "250k"}}, "unknown model"),
            ({"model": {"sol": "250k"}}, "unsupported harness: codex"),
            ({"model": {"sonnet": "250k", "claude-sonnet-5-5": "250k"}}, "duplicate context model"),
        ]
        for count in (True, None, 250000.0, "2.5k", "auto", "-1", 0):
            cases.append(({"default": count}, "positive integer tokens"))
        for scope in ({"default": 250}, {"harness": {"claude": "99k"}}, {"model": {"haiku": 99999}}):
            cases.append((scope, "claude minimum is 100000 tokens"))
        for value, message in cases:
            with self.subTest(value=value):
                self.config(value)
                with self.assertRaisesRegex(ValueError, message):
                    routing.settings()

    def test_models_view_omits_inherit_and_shows_effective_tokens(self):
        ready = (True, "", Readiness(state="ready", executable="/fake"))
        with patch("delegate.harnesses.Adapter.ready", return_value=ready):
            self.assertNotIn("context=", server.models_text())
            self.config({"harness": {"claude": "250k"}, "model": {"sonnet": "100k"}})
            text = server.models_text()
        self.assertEqual(text.count("context=100000"), 1)
        self.assertEqual(text.count("context=250000"), 3)

    def test_final_env_and_fake_run_leave_all_user_configs_byte_identical(self):
        home = Path.home()
        paths = [
            home / name
            for name in (".claude/settings.json", ".codex/config.toml", ".config/opencode/opencode.json", ".pi/agent/settings.json")
        ]
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"synthetic sentinel\n\x00unchanged\n")
        launcher = home / "fake-claude"
        launcher.write_text(f"#!{sys.executable}\nimport json, os\nprint(json.dumps(os.environ.get({WINDOW!r})))\n")
        launcher.chmod(0o700)
        request = Request("claude", "claude-sonnet-5-5", "", str(home), str(home / "brief"))
        lane = Lane("personal", "claude", "subscription")
        before = {p: p.read_bytes() for p in paths}
        with patch.dict(os.environ, {WINDOW: "777777"}):
            for cap in (None, "250k"):
                self.config({} if cap is None else {"default": cap})
                config = config_dir("delegate") / "models.json"
                config_before = config.read_bytes()
                for resume in (None, "saved-vendor-session"):
                    for selected in (None, lane):
                        with self.subTest(cap=cap, resume=resume, lane=selected):
                            env = worker_env(request.cwd)
                            self.assertNotIn(WINDOW, env)
                            harness = harnesses.ADAPTERS["claude"].make(env)
                            with patch("delegate.worker.projects.admit", return_value=selected):
                                spec = worker.launch_spec(
                                    harness,
                                    replace(request, resume=resume),
                                    session_record(attempt_id="a" * 32),
                                    env,
                                    str(launcher),
                                    "task",
                                )
                            expected = None if cap is None else "250000"
                            self.assertEqual(spec.env.get(WINDOW), expected)
                            self.assertNotIn(WINDOW, env)
                            result = invoke(
                                subprocess.run,
                                spec.argv,
                                input=spec.stdin,
                                env=spec.env,
                                cwd=spec.cwd,
                                capture_output=True,
                                text=True,
                                check=True,
                                timeout=5,
                            )
                            self.assertEqual(json.loads(result.stdout), expected)
                            self.assertEqual({p: p.read_bytes() for p in paths}, before)
                            self.assertEqual(config.read_bytes(), config_before)
                            harness.cleanup()
            self.assertEqual(os.environ[WINDOW], "777777")
