"""Keep next-generation dependencies in a fresh interpreter."""

import os
import subprocess
import sys
import unittest
from pathlib import Path


class MCPTests(unittest.TestCase):
    def test_socket_free_cases(self):
        root = Path(__file__).resolve().parents[2]
        run = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(Path(__file__).parent), "-p", "mcp_cases.py", "-v"],
            env=dict(os.environ, PYTHONPATH=str(root / "src")),
            capture_output=True,
            text=True,
            timeout=40,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_loopback_and_native_cases(self):
        root = Path(__file__).resolve().parents[2]
        run = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(Path(__file__).parent), "-p", "network_cases.py", "-v"],
            env=dict(os.environ, PYTHONPATH=str(root / "src")),
            capture_output=True,
            text=True,
            timeout=100,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
