"""Every test runs in its own home: HOME, XDG, CODEX_HOME and Delegate directories point into a fresh temp dir, and opening a file under the
real user's agent or config folders (~/.config, ~/.codex, ~/.claude, ~/.opencode, ~/.local/share) fails the test (an audit hook).
Imported first by every test module: `import hermetic  # noqa`. A test that needs the real thing is not a unit test.
"""

import asyncio
import os
import shutil
import sys
import sysconfig
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from any_clock import Deadline, poll
from any_clock.testing import FakeClock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))  # delegate.* in the plugin tree

REAL_HOME = os.path.realpath(os.path.expanduser("~"))
# uv can install the interpreter inside ~/.local/share; its stdlib is runtime code, not user state.
STDLIB = os.path.realpath(sysconfig.get_path("stdlib")) + os.sep
FORBIDDEN = tuple(
    os.path.join(REAL_HOME, d) + os.sep for d in (".config", ".codex", ".claude", ".opencode", os.path.join(".local", "share"))
)
FORBIDDEN_EXACT = tuple(os.path.join(REAL_HOME, d) for d in (".config", ".codex", ".claude", ".opencode"))
ROOT = tempfile.mkdtemp(prefix="delegate-test-")
_ENV = (
    "HOME",
    "USERPROFILE",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "CODEX_HOME",
    "DELEGATE_CONFIG_DIR",
    "TMPDIR",
    "DELEGATE_DATA_DIR",
    "CLAUDE_CONFIG_DIR",
    "DELEGATE_POLICY_BLOCKS",
)


def _audit(event: str, args: tuple[object, ...]) -> None:
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        p = os.fsdecode(args[0])
        if p.startswith(("/", REAL_HOME)) and not p.startswith(STDLIB) and (p.startswith(FORBIDDEN) or p in FORBIDDEN_EXACT):
            raise PermissionError("hermetic: a test opened the real %s" % p)


def home(base: str | os.PathLike[str]) -> Path:
    """Point the process environment at a fresh home under `base`; returns the home path."""
    h = Path(base)
    for sub in (".config", ".local/share", "cfg", "data", "tmp"):
        (h / sub).mkdir(parents=True, exist_ok=True)
    for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "CLAUDE_CONFIG_DIR", "DELEGATE_POLICY_BLOCKS"):
        os.environ.pop(k, None)
    os.environ.update(
        HOME=str(h),
        USERPROFILE=str(h),
        CODEX_HOME=str(h / ".codex"),
        DELEGATE_CONFIG_DIR=str(h / "cfg"),
        DELEGATE_DATA_DIR=str(h / "data"),
        TMPDIR=str(h / "tmp"),
        DELEGATE_NOTIFY="0",
    )
    return h


if not getattr(sys, "_delegate_hermetic", False):
    sys._delegate_hermetic = True
    sys.addaudithook(_audit)
    home(ROOT)
    _run = unittest.TestCase.run

    def run(self: unittest.TestCase, result: unittest.TestResult | None = None):
        saved = {k: os.environ.get(k) for k in _ENV}
        d = tempfile.mkdtemp(prefix="t-", dir=ROOT)
        home(d)
        try:
            return _run(self, result)
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
            shutil.rmtree(d, ignore_errors=True)

    patch.object(unittest.TestCase, "run", run).start()


HANG_CAP = 120  # Infrastructure guard only; behaviour is decided by events or injected timestamps.


def frozen_time(now: float = 1000.0) -> FakeClock:
    """A shelf clock for admission and period tests; advancing it never sleeps."""
    return FakeClock(now)


def wait_for[T](fn: Callable[[], T | None]) -> T:
    """Wait for truthy evidence; propagate read errors and report the missing event on a hang."""

    async def read(_previous: T | None = None) -> T | None:
        return fn()

    result = asyncio.run(poll(read, read, settled=bool, wait=asyncio.sleep, delay=0.03, deadline=Deadline.after(HANG_CAP, time.monotonic)))
    if not result.settled or result.value is None:
        raise AssertionError(f"event not observed: {fn} (last value: {result.value!r})")
    return result.value
