"""Run the new dependency generation in its own interpreter."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class IsolatedCore(unittest.TestCase):
    def test_core_in_fresh_interpreter(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        run = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", str(Path(__file__).parent), "-p", "cases.py", "-v"],
            env=env,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=100,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_machine_registry_in_fresh_interpreter(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        run = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", str(Path(__file__).parent), "-p", "registry_cases.py", "-v"],
            env=env,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_evidence_in_fresh_interpreter(self):
        run = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(Path(__file__).parent), "-p", "evidence_cases.py", "-v"],
            env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_console_in_fresh_interpreter(self):
        run = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(Path(__file__).parent), "-p", "console_cases.py", "-v"],
            env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
