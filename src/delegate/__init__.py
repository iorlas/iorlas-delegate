"""Detached delegates with vendored shelf dependencies."""

import sys
from pathlib import Path

VENDOR_DIR = str(Path(__file__).resolve().parents[2] / "skills/delegate/_vendor")
sys.path.insert(0, VENDOR_DIR)
