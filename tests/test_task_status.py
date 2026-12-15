"""Task status projection and sanitization, independent of the MCP transport."""

import unittest
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401

from delegate import console
from delegate.records import Session
from delegate.task_status import task_message


class TaskStatus(unittest.TestCase):
    def test_task_messages_cover_states_and_sanitize_titles(self):
        row = Session(
            session_id="abcdef0123456789",
            title="Poll cost: steps 1,3,4",
            role="think",
            harness="codex",
            model="gpt-6.1-sol",
            state="running",
            created_at=100,
            started_at=100,
            updated_at=110,
            session_dir=str(Path.home()),
        )
        summary = console.ActivitySummary(commands={"total": 3}, last_activity_at=110)
        prefix = "Poll cost: steps 1,3,4 · think · sol · "
        cases: list[tuple[Session, str]] = [
            ({"state": "launching"}, "launching · 2m"),
            ({"state": "queued"}, "queued"),
            ({"reason": "queued: provider PRIVATE busy (2 of 2)"}, "queued · provider busy 2/2"),
            ({}, "running · 3 commands · 2m"),
            ({"phase": "verifying"}, "verifying · 2m"),
            ({"state": "verifying"}, "verifying · 2m"),
            ({"state": "unknown"}, "unknown · 2m"),
            ({"stop_requested": True}, "stop requested · 2m"),
            ({"state": "done", "ended_at": 142}, "done · 42s"),
            ({"state": "stopped", "ended_at": 142}, "cancelled · 42s"),
            ({"state": "interrupted", "ended_at": 142}, "failed · worker error · 42s"),
            ({"state": "failed", "ended_at": 142, "outcome": {"reason": "rate_limited"}}, "failed · rate limited · 42s"),
            ({"state": "failed", "ended_at": 142, "outcome": {"reason": "/private/raw error"}}, "failed · worker error · 42s"),
        ]
        for changes, expected in cases:
            with self.subTest(changes=changes), patch("delegate.task_status.is_stuck", return_value=False):
                changed = row.copy()
                changed.update(changes)
                self.assertEqual(task_message(changed, summary, 220), prefix + expected)
        with patch("delegate.task_status.is_stuck", return_value=True):
            self.assertEqual(task_message(row, summary, 710), prefix + "no activity 10m")
        for title, expected in (
            ("  Hello\n\tworld\x00\x1b\u202e  ", "Hello world"),
            ("x" * 200, "x" * 48),
            ("Hello \x00 world", "Hello world"),
            ("調査 🚀 café", "調査 🚀 café"),
            ("", "abcdef01"),
        ):
            self.assertEqual(task_message(Session(row, title=title), summary, 220), expected + " · think · sol · running · 3 commands · 2m")
        self.assertIn(" · luna · ", task_message(Session(row, actual_model="gpt-6-luna"), summary, 220))
        long = task_message(Session(row, title="x" * 200, model="custom-" * 20), summary, 220)
        self.assertLessEqual(len(long), 120)
        self.assertTrue(long.endswith("running · 3 commands · 2m"))
        self.assertEqual(task_message(Session(row, state="done", ended_at=142), summary, 9999), prefix + "done · 42s")
