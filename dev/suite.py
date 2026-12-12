#!/usr/bin/env python3
"""Run the delegate unittest suite from any directory."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
if __name__ == "__main__":
    sys.exit(not unittest.TextTestRunner().run(suite).wasSuccessful())
