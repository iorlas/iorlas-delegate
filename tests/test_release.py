"""The release script's pure parts: the version bump and the changelog entry."""

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

import hermetic  # noqa: F401  (a home of its own for every test)

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release", ROOT / "dev" / "release.py")
release = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
spec.loader.exec_module(release)  # type: ignore[union-attr]

MARKET = '{"plugins": [\n {"name": "other", "version": "0.1.0"},\n {"name": "iorlas-delegate", "version": "0.1.0"}\n]}\n'


class Bump(unittest.TestCase):
    def test_plugin_version(self):
        self.assertEqual(release.bump_version('{\n  "version": "0.1.0"\n}', "0.1.0", "0.2.0"), '{\n  "version": "0.2.0"\n}')

    def test_only_the_named_entry(self):
        out = release.bump_version(MARKET, "0.1.0", "0.2.0", "iorlas-delegate")
        self.assertIn('"other", "version": "0.1.0"', out)
        self.assertIn('"iorlas-delegate", "version": "0.2.0"', out)

    def test_wrong_old_version_refuses(self):
        with self.assertRaises(SystemExit):
            release.bump_version(MARKET, "9.9.9", "0.2.0", "iorlas-delegate")


class Changelog(unittest.TestCase):
    def test_new_file_then_newest_first(self):
        first = release.render_changelog("", "0.2.0", ["a", "b"], "2026-12-14")
        self.assertEqual(first, "# Changelog\n\n## 0.2.0 - 2026-12-14\n\n- a\n- b\n\n")
        second = release.render_changelog(first, "0.3.0", ["c"], "2026-12-15")
        self.assertLess(second.index("0.3.0"), second.index("0.2.0"))
        self.assertEqual(second.count("# Changelog"), 1)


class Cli(unittest.TestCase):
    def run_script(self, *args: str) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, str(ROOT / "dev" / "release.py"), *args]
        return subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603

    def test_help_exits_zero_and_prints_usage(self):
        done = self.run_script("--help")
        self.assertEqual(done.returncode, 0)
        self.assertIn("usage", done.stdout)

    def test_unknown_flag_exits_two(self):
        self.assertEqual(self.run_script("--nope").returncode, 2)
