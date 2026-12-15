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
        for pattern, timeout in (
            ("cases.py", 100),
            ("registry_cases.py", 300),
            ("evidence_cases.py", 300),
            ("console_cases.py", 300),
            ("mcp_cases.py", 300),
            ("network_cases.py", 300),
            ("verification_cases.py", 300),
        ):
            with self.subTest(suite=pattern):
                result = invoke(
                    subprocess.run,
                    [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(Path(__file__).parent), "-p", pattern, "-v"],
                    env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT / "tests")))),
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
