"""Delegate decisions consume shelf observations without native payload decoding."""

import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import hermetic  # noqa: F401
from any_agent import ClaudeHarness, CodexHarness, QuotaReading, QuotaWindow
from any_agent.events import CmdEnd, ToolEnd
from sessions import session_record

from delegate import console, policy, quota, worker
from delegate.registry import Registry, Request


class ShelfBoundary(unittest.TestCase):
    def test_multiple_quota_sources_keep_payload_and_alert_labels(self):
        def reading(source: str):
            return (
                QuotaReading(source=source, at=10, windows=(QuotaWindow(name="short", window_minutes=15, used_percent=85, resets_at=310),)),
            )

        with (
            patch.object(CodexHarness, "quota", return_value=reading("first")),
            patch.object(ClaudeHarness, "quota", return_value=reading("second")),
        ):
            limits = quota.snapshot()
        self.assertEqual(set(limits), {"first", "second"})
        self.assertEqual(limits["second"]["windows"], [{"label": "15 min", "used": 85, "resets_at": 310, "window_minutes": 15}])
        self.assertEqual(
            [row["text"] for row in console.issues([], [], limits, 10)],
            ["First 15 min will-run-out · 85% used", "Second 15 min will-run-out · 85% used"],
        )

    def test_unavailable_quota_and_unsupported_console_turns(self):
        with patch.object(CodexHarness, "quota", side_effect=OSError("unreadable")):
            self.assertEqual(quota.snapshot(), {})
        self.assertEqual(console.turns(session_record(harness="claude", transcript={"path": "/missing"})), ())

    def test_completed_commands_and_file_paths_are_observations(self):
        guard = policy.Filter(read_only=True, after_fact=True)
        for text in ("curl https://example.test", "git push", "touch file"):
            self.assertIsNone(guard(CmdEnd(id="c", text=text, exit=0)))
        self.assertTrue(any("curl" in finding for finding in guard.findings))
        self.assertIsNone(guard(ToolEnd(id="t", name="Write", paths=("report.txt",), arg=".ssh/key")))
        self.assertIn("reported file edit in read-only role", guard.findings)
        self.assertIsNotNone(guard(ToolEnd(id="t", name="Read", paths=("safe", str(Path.home() / ".ssh/key")))))

    def test_supervisor_keeps_codex_parent_and_host(self):
        brief = Path.home() / "brief"
        brief.write_text("inspect")
        request = Request("claude", "", "", str(Path.home()), str(brief))
        with (
            patch.dict(os.environ, {"CODEX_THREAD_ID": "codex-parent"}),
            patch("delegate.registry.identity", return_value={}),
            patch("delegate.worker.identity", return_value={}),
            patch("delegate.worker.invoke", return_value=Mock(pid=123)) as launch,
            patch("delegate.worker.threading.Thread"),
        ):
            for name in ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "CLAUDE_CODE_HOST_SESSION_ID"):
                os.environ.pop(name, None)
            session = worker.spawn(request)
            env = launch.call_args.kwargs["env"]
            with patch.dict(os.environ, env, clear=True):
                registry = Registry()
                self.assertEqual(registry.parent, "codex-parent")
                self.assertEqual(registry.host, "Codex")
                self.assertEqual(registry.read(registry.base / session, "state.json")["identity"]["host"], "Codex")
