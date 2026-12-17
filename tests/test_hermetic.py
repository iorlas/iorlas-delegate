"""The suite never reads the machine it runs on: a test's home, config dir and temp dir are its own, and the real agent folders are shut."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

import hermetic


class Hermetic(unittest.TestCase):
    def test_home_and_config_are_this_tests_own(self):
        self.assertNotEqual(os.path.realpath(os.environ["HOME"]), hermetic.REAL_HOME)
        for k in ("HOME", "CODEX_HOME", "DELEGATE_CONFIG_DIR", "DELEGATE_DATA_DIR", "TMPDIR"):
            self.assertTrue(os.path.realpath(os.environ[k]).startswith(os.path.realpath(hermetic.ROOT)), k)
        self.assertEqual(Path.home(), Path(os.environ["HOME"]))

    def test_inherited_overrides_are_isolated_and_restored(self):
        outer = {
            "DELEGATE_DATA_DIR": str(Path.home() / "synthetic-outer-data"),
            "CLAUDE_CONFIG_DIR": str(Path.home() / "synthetic-outer-claude"),
            "DELEGATE_POLICY_BLOCKS": str(Path.home() / "synthetic-outer-receipts"),
        }

        def check_environment():
            data = Path(os.environ["DELEGATE_DATA_DIR"])
            self.assertEqual(data, Path.home() / "data")
            self.assertTrue(data.is_dir())
            self.assertNotEqual(str(data), outer["DELEGATE_DATA_DIR"])
            self.assertNotIn("CLAUDE_CONFIG_DIR", os.environ)
            self.assertNotIn("DELEGATE_POLICY_BLOCKS", os.environ)
            with patch.dict(os.environ, DELEGATE_DATA_DIR=str(Path.home() / "synthetic-override")):
                self.assertEqual(os.environ["DELEGATE_DATA_DIR"], str(Path.home() / "synthetic-override"))
            self.assertEqual(os.environ["DELEGATE_DATA_DIR"], str(data))

        with patch.dict(os.environ, outer):
            result = unittest.TestResult()
            unittest.FunctionTestCase(check_environment).run(result)
            self.assertEqual(result.testsRun, 1)
            self.assertEqual(result.errors, [])
            self.assertEqual(result.failures, [])
            self.assertEqual({key: os.environ.get(key) for key in outer}, outer)

    def test_opening_the_real_config_fails_the_test(self):
        for p in (".config/delegate/state.json", ".codex/auth.json", ".claude/settings.json", ".opencode/x"):
            with self.assertRaises(PermissionError, msg=p):
                open(os.path.join(hermetic.REAL_HOME, p))

    def test_each_test_gets_a_fresh_config_dir(self):
        marker = Path(os.environ["DELEGATE_CONFIG_DIR"]) / "marker"
        self.assertFalse(marker.exists())  # no earlier test's file is here, whatever the order
        marker.write_text("x")
