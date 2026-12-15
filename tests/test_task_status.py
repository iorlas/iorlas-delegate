"""Task status projection and sanitization, independent of the MCP transport."""

import unittest
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent import events

from delegate import console
from delegate.activity import ActivitySink
from delegate.records import Session
from delegate.registry import Registry, Request
from delegate.task_status import clean, output_tail, task_message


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
                self.assertEqual(
                    task_message(changed, summary, 220),
                    ({"running": "▶", "done": "✅", "cancelled": "⏹", "failed": "❌", "stop": "⏹"}.get(expected.split()[0], "⏳"))
                    + " "
                    + prefix
                    + expected,
                )
        with patch("delegate.task_status.is_stuck", return_value=True):
            self.assertEqual(task_message(row, summary, 710), "⚠️ " + prefix + "no activity 10m")
        for title, expected in (
            ("  Hello\n\tworld\x00\x1b\u202e  ", "Hello world"),
            ("x" * 200, "x" * 48),
            ("Hello \x00 world", "Hello world"),
            ("調査 🚀 café", "調査 🚀 café"),
            ("", "abcdef01"),
        ):
            self.assertEqual(
                task_message(Session(row, title=title), summary, 220), "▶ " + expected + " · think · sol · running · 3 commands · 2m"
            )
        self.assertIn(" · luna · ", task_message(Session(row, actual_model="gpt-6-luna"), summary, 220))
        long = task_message(Session(row, title="x" * 200, model="custom-" * 20), summary, 220)
        self.assertLessEqual(len(long), 120)
        self.assertTrue(long.endswith("running · 3 commands · 2m"))
        self.assertEqual(task_message(Session(row, state="done", ended_at=142), summary, 9999), "✅ " + prefix + "done · 42s")

    def fixture(self):
        brief = Path.home() / "input.txt"
        brief.write_text("Fix \x1b[31mstatus\x1b[0m api_key=synthetic-secret\nsecond line")
        registry = Registry("status-test")
        directory = registry.create(Request("codex", "model", "high", str(Path.home()), str(brief), role="think"))
        registry.update(directory, state="running", started_at=100)
        return registry, directory

    def test_events_supply_cached_command_and_latest_message_tail(self):
        registry, directory = self.fixture()
        sink = ActivitySink(registry, directory, "one", 100000)
        sink.feed(events.Msg(text="old message"))
        sink.feed(events.Cmd(id="cmd", text="/usr/bin/pytest -q tests/test_task_status.py"))
        sink.feed(events.Msg(text="discard\n\nfirst\n\x1b[32msecond\x1b[0m\napi_key=synthetic-secret\n"))
        path = directory / "activity.jsonl"
        console.activity_summary.cache_clear()
        with patch("delegate.console.activity", wraps=console.activity) as read:
            summary = console.activity_summary(path, console.stamp(path))
            self.assertEqual(console.activity_summary(path, console.stamp(path)), summary)
            read.assert_called_once()
        row = registry.status(directory.name)
        with patch("delegate.task_status.is_stuck", return_value=False):
            message = task_message(row, summary, 220)
        self.assertIn("last: pytest -q tests/test_task", message)
        self.assertEqual(
            message.splitlines()[1:],
            [
                "in: Fix status api_key=[REDACTED]",
                "│ first",
                "│ second",
                "│ api_key=[REDACTED]",
            ],
        )
        self.assertNotIn("synthetic-secret", message)
        self.assertNotIn("old message", message)
        self.assertEqual(summary["output_tail"], ["first", "second", "api_key=[REDACTED]"])

    def test_terminal_uses_result_tail_and_cancel_excludes_prose(self):
        registry, directory = self.fixture()
        registry.finish(directory, {"state": "done", "summary": {"text": "head\nlast one\n\nlast two\nlast three"}})
        row = registry.status(directory.name)
        summary = console.ActivitySummary(output_tail=["stale activity"])
        self.assertEqual(task_message(row, summary, 220).splitlines()[-3:], ["│ last one", "│ last two", "│ last three"])
        for state, stop in (("stopped", False), ("running", True)):
            with self.subTest(state=state):
                cancelled = Session(row, state=state, stop_requested=stop)
                message = task_message(cancelled, summary, 220)
                self.assertNotIn("│", message)
                self.assertNotIn("last one", message)
                self.assertNotIn("stale activity", message)

    def test_caps_cleaning_urls_and_legacy_rows(self):
        registry, directory = self.fixture()
        row = registry.status(directory.name)
        row.update(title="T" * 200, model="M" * 200, brief_preview="B" * 200)
        summary = console.ActivitySummary(last_command="/bin/pytest " + "a" * 200, output_tail=["x" * 200, "x" * 200, "x" * 200, "x" * 200])
        with patch("delegate.task_status.is_stuck", return_value=False):
            message = task_message(row, summary, 220)
            legacy = row.copy()
            legacy.pop("brief_preview")
            legacy.pop("answer_preview", None)
            self.assertEqual(len(task_message(legacy, {}, 220).splitlines()), 1)
        self.assertLessEqual(len(message), 500)
        self.assertLessEqual(len(message.splitlines()[0]), 120)
        self.assertEqual(len(message.splitlines()[1][4:]), 80)
        self.assertEqual([len(line[2:]) for line in message.splitlines()[2:]], [80] * 3)
        self.assertEqual(clean("\x1b]0;hidden\x07\x1b[31mhello\x1b[0m\x00\u202e https://example.org/a", 80), "hello https://example.org/a")
        self.assertEqual(output_tail("token=\nsynthetic-secret\nhello"), ["token=", "[REDACTED]", "hello"])
        self.assertEqual(output_tail("api_\x1b[31mkey=synthetic-secret"), ["api_key=[REDACTED]"])
