"""Silence is diagnostic; provider queues never count as stuck."""

import unittest

import hermetic  # noqa: F401
from sessions import session_record

from delegate.stuck import stuck


class Stuck(unittest.TestCase):
    def test_queue_and_long_tool_predicate(self):
        for state in ("running", "launching", "verifying"):
            self.assertTrue(stuck(session_record(state=state), 1000, "claude"))
        self.assertTrue(stuck(session_record(state="running", phase="verifying"), 540, "claude"))
        self.assertFalse(stuck(session_record(state="done"), 1000, "codex"))
        self.assertFalse(stuck(session_record(state="launching", reason="queued: provider busy"), 1000, "codex"))
