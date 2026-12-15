"""Make direct script entrypoints use the same package as module launches."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
__import__("delegate")
