"""Keep each integration suite in a fresh interpreter and report each independently."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

import hermetic

from delegate.process import invoke

ROOT = Path(hermetic.__file__).resolve().parents[1]


class FreshInterpreters(unittest.TestCase):
    def test_isolated_suites(self):
        for suite in ["cases", "registry", "evidence", "console", "mcp", "network", "verification"]:
            pattern = suite + "_cases.py" if suite != "cases" else "cases.py"
            with self.subTest(suite=pattern):
                result = invoke(
                    subprocess.run,
                    [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(Path(__file__).parent), "-p", pattern, "-v"],
                    env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT / "tests")))),
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    timeout=600,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
