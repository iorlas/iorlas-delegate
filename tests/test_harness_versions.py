"""Release advice stays advisory, cached and shared across model profiles."""

import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import any_agent as agent
import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from any_agent.version import PI_PIN, harness_version
from any_agent.version_check import check_version

from delegate import harnesses
from delegate.server import models_text


class HarnessVersions(unittest.TestCase):
    def test_cached_release_checks_and_offline_misses_preserve_admission(self):
        exe = Path.home() / "pi"
        exe.write_text(f"#!/bin/sh\nprintf '{PI_PIN}\\n'\n")
        exe.chmod(0o755)
        env = {"HOME": str(Path.home()), "PATH": str(exe.parent)}
        fetch, clock = Mock(return_value="99.0.0"), Mock(return_value=100.0)

        def check(kind: str, installed: str, env: dict[str, str], **kwargs: float):
            self.assertLessEqual(kwargs["timeout"], 1)
            return check_version(kind, installed, env, fetch=fetch, now=clock)

        with patch("any_agent.readiness.check_version", side_effect=check):
            for latest, behind, stamp in (("99.0.0", False, 100.0), (PI_PIN, False, 3701.0), (None, False, 7302.0)):
                clock.return_value, fetch.return_value = stamp, latest
                for _ in range(2):
                    ok, reason, evidence = harnesses.ADAPTERS["pi"].ready("", env)
                    self.assertTrue(ok)
                    self.assertIn("login unverified", reason)
                    self.assertEqual(evidence.version, PI_PIN)
                    self.assertEqual(evidence.harness_version, harness_version("pi", PI_PIN, latest))
                    if evidence.harness_version is None:
                        raise AssertionError
                    self.assertEqual(evidence.harness_version.behind, behind)
            self.assertEqual(fetch.call_count, 3)

    def test_models_groups_shared_opencode_profiles_and_exposes_exact_advice(self):
        def probe(harness: agent.Harness, env: dict[str, str], **kwargs: object):
            return Readiness(
                state="ready", version="1.0.0", executable="/cli", harness_version=harness_version(harness.kind, "1.0.0", "2.0.0")
            )

        with patch("delegate.harnesses.readiness", side_effect=probe):
            text = models_text()
        for kind, command in (
            ("codex", "codex update"),
            ("claude", "claude update"),
            ("opencode", "opencode upgrade"),
        ):
            line = f"{kind}: installed 1.0.0; latest 2.0.0; behind; upgrade: {command}"
            self.assertEqual(text.count(line), 1)
        pin = harness_version("pi", "1.0.0", "2.0.0")
        self.assertIn(f"pi: installed 1.0.0; pinned {pin.pinned}; upgrade: {pin.upgrade}", text)
        self.assertNotIn("pi: installed 1.0.0; latest", text)
        self.assertNotIn("grok: installed", text)
        self.assertIn("grok = grok/xai/grok-4.7", text)

    def test_unknown_release_does_not_claim_behind_or_hide_upgrade_command(self):
        with patch("delegate.harnesses.readiness", return_value=Readiness(state="not_ready", reason="absent")):
            text = models_text()
        pin = harness_version("pi", None, None)
        self.assertIn(f"pi: installed unknown; pinned {pin.pinned}; upgrade: {pin.upgrade}", text)
        self.assertNotIn("; behind", text)
