"""Stdlib-only event polling, also usable by the standalone fake CLIs."""

import time
from collections.abc import Callable

HANG_CAP = 120  # Infrastructure guard; tests decide behaviour with events or injected timestamps.


def wait_for[T](fn: Callable[[], T | None], timeout: float = HANG_CAP) -> T:
    deadline = time.monotonic() + timeout
    value = fn()
    while not value and time.monotonic() < deadline:
        time.sleep(0.01)
        value = fn()
    if not value:
        raise AssertionError(f"event not observed: {fn} (last value: {value!r})")
    return value
