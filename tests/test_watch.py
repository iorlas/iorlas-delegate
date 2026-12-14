"""One-shot delivery with a fake clock and hermetic registry records."""

import json
import os
import subprocess
import sys
import time
import unittest
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from typing import override
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401
from any_agent.procs import Worker
from any_agent.testing import FakeRun
from atomic_io import atomic_write_json

from delegate import __main__ as cli
from delegate.console import Data
from delegate.process import invoke
from delegate.records import Session
from delegate.registry import Registry, Request
from delegate.server import session_line
from delegate.watch import CURSOR_CAP, claim, event_line, is_stuck, owner_registry, stuck, watch
from delegate.watch_state import command
from delegate.worker import execute


class Watch(unittest.TestCase):
    @override
    def setUp(self):
        self.home = Path(os.environ["HOME"])
        self.env = patch.dict(os.environ, {"DELEGATE_DATA_DIR": str(self.home / "data"), "CLAUDE_CODE_SESSION_ID": "owner-a"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.observe = patch("delegate.registry.observation", return_value="matching")
        self.observe.start()
        self.addCleanup(self.observe.stop)
        self.registry = Registry()
        self.brief = self.home / "brief.txt"
        self.brief.write_text("fake agent")
        self.now = time.time()
        self.elapsed = 0.0
        self.action = lambda: None

    def create(self, state: str = "running", parent: str = "owner-a", owner: str = "My task"):
        registry = Registry(parent)
        directory = registry.create(Request("codex", "fake", "low", str(self.home), str(self.brief), title="scout", owner=owner))
        registry.update(directory, state=state, created_at=self.now, started_at=self.now)
        return directory

    def finish(self, directory: Path, state: str = "done", answer: str = "Answer\nsecond line"):
        self.registry.finish(directory, {"state": state, "summary": {"text": answer}})
        self.registry.update(directory, ended_at=self.now + self.elapsed)

    def sleep(self, seconds: float):
        self.elapsed += seconds
        self.action()

    def run_watch(self, timeout: float | None = 3, owner: str | None = None, *, follow: bool = False, heartbeat: float = 0):
        output = StringIO()
        with redirect_stdout(output):
            rc = watch(
                owner,
                timeout,
                follow=follow,
                heartbeat=heartbeat,
                clock=lambda: self.now + self.elapsed,
                monotonic=lambda: self.elapsed,
                sleep=self.sleep,
            )
        return rc, output.getvalue().rstrip()

    def test_follow_events_continue_until_quiet(self):
        first, second = self.create(), self.create()

        def finish():
            if self.elapsed == 1:
                self.finish(first, "failed")
            if self.elapsed == 2:
                self.finish(second)

        self.action = finish
        rc, output = self.run_watch(follow=True)
        lines = output.splitlines()
        self.assertEqual(rc, 0)
        self.assertTrue(lines[0].startswith("watching: 2 running"))
        self.assertTrue(lines[1].startswith("watching: 1 running"))
        self.assertTrue(lines[2].startswith("failed " + first.name[:8]))
        self.assertTrue(lines[3].startswith("done " + second.name[:8]))
        self.assertEqual(lines[4:], ["all quiet: no active sessions"])
        self.assertEqual(self.elapsed, 2)
        self.assertEqual(self.run_watch(timeout=0), (2, "no events"))

    def test_follow_cursor_after_one_shot_and_owner_scope(self):
        first = self.create()
        self.finish(first)
        self.assertEqual(self.run_watch()[0], 0)
        second = self.create(parent="owner-b", owner="Other")
        self.assertEqual(self.run_watch(follow=True), (0, "all quiet: no active sessions"))
        rc, output = self.run_watch(follow=True, owner="Other", timeout=0)
        self.assertEqual(rc, 2)
        self.assertIn(second.name[:8], output)
        self.assertNotIn(first.name[:8], output)

    def test_follow_only_id_changes_emit_status_and_bound_titles(self):
        first = self.create()
        self.registry.update(first, title="word\n" * 100)
        self.create(state="launching")

        def progress():
            self.registry.update(first, title="changed", state="verifying")

        self.action = progress
        rc, output = self.run_watch(follow=True)
        lines = output.splitlines()
        self.assertEqual(rc, 2)
        self.assertEqual(len(lines), 2)
        self.assertLessEqual(len(lines[0]), 160)
        self.assertEqual(lines[-1], "watch ended: no more events (timeout)")

    def test_follow_queue_and_heartbeat_floor(self):
        directory = self.create(state="launching")
        self.registry.update(directory, reason="queued: provider busy")
        rc, output = self.run_watch(follow=True, timeout=601, heartbeat=1)
        self.assertEqual(rc, 2)
        self.assertIn("watching: 0 running", output)
        self.assertIn("1 queued", output)
        self.assertEqual(
            [line for line in output.splitlines() if line.startswith("still running:")],
            ["still running: 1, oldest silent 5 min", "still running: 1, oldest silent 10 min"],
        )

    def test_follow_defaults_and_stuck_event_does_not_end_stream(self):
        directory = self.create()
        with patch.dict(os.environ, {"DELEGATE_STUCK_AFTER_S": "2"}):
            rc, output = self.run_watch(follow=True, timeout=None)
        self.assertEqual(rc, 2)
        self.assertEqual(self.elapsed, 1800)
        self.assertEqual(sum(line.startswith("stuck " + directory.name[:8]) for line in output.splitlines()), 1)
        self.assertNotIn("still running:", output)

    def test_follow_empty_and_invalid_heartbeat(self):
        self.assertEqual(self.run_watch(follow=True), (0, "all quiet: no active sessions"))
        for heartbeat in (-1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                self.run_watch(follow=True, heartbeat=heartbeat)
        with self.assertRaisesRegex(ValueError, "requires --follow"):
            self.run_watch(heartbeat=5)

    def test_fake_agent_completion_while_armed(self):
        directory = self.registry.create(
            Request("claude", "fake", "low", str(self.home), str(self.brief), exe=sys.executable, title="fake agent")
        )
        fake = FakeRun(
            agent.RunOutcome(
                summary=agent.Summary(rc=0, text="fake answer"),
                worker=Worker(pid=7654321, pgid=7654321, start="fixture", boot="fixture"),
            )
        )

        def run(h: agent.Harness, spec: agent.LaunchSpec, timeout: float, hooks: agent.RunHooks, **_kw: object):
            return fake(h, spec, timeout, hooks)

        self.action = lambda: execute(directory)
        with patch("delegate.worker.agent.run", side_effect=run):
            code, line = self.run_watch()
        self.assertEqual(code, 0)
        self.assertIn(f"done {directory.name[:8]} fake agent · fake answer", line)

    def test_terminal_events_and_exact_lines(self):
        for state, code in (("done", 0), ("failed", 1), ("stopped", 0), ("interrupted", 0)):
            with self.subTest(state=state):
                directory = self.create()
                self.finish(directory, state)
                rc, line = self.run_watch()
                self.assertEqual(rc, code)
                self.assertEqual(
                    line,
                    f"{state} {directory.name[:8]} scout · Answer · next: sessions {directory.name[:8]}"
                    + "; then re-run: "
                    + command(self.registry),
                )
                print(line)

    def test_failed_cause_is_one_line(self):
        directory = self.create()
        self.registry.finish(directory, {"state": "failed", "outcome": {"reason": "hung", "detail": "silence\nmore"}})
        rc, line = self.run_watch()
        self.assertEqual(rc, 1)
        self.assertIn(" · hung: silence · next:", line)

    def test_stuck_transition_shared_with_wait_sessions_console(self):
        directory = self.create()
        with patch.dict(os.environ, {"DELEGATE_STUCK_AFTER_S": "2"}):
            rc, line = self.run_watch()
            self.assertEqual(rc, 1)
            self.assertEqual(
                line,
                f"stuck {directory.name[:8]} scout · no activity for 2 s · next: sessions {directory.name[:8]}, stop {directory.name[:8]}"
                + "; then re-run: "
                + command(self.registry),
            )
            print(line)
            self.registry.update(directory, created_at=time.time() - 5, started_at=time.time() - 5)
            row = self.registry.status(directory.name)
            self.assertTrue(Data(self.registry).row(row)["stuck"])
            self.assertIn(" stuck ", session_line(row))
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(cli.wait(directory.name, 1), 1)
            self.assertIn("stuck " + directory.name[:8], output.getvalue())
            self.assertFalse((directory / "reported").exists())
            self.assertEqual(self.run_watch(timeout=0), (2, "no events"))
        self.finish(directory)
        self.assertEqual(self.run_watch()[0], 0)

    def test_owners_and_rearm(self):
        directory = self.create()
        other = self.create(state="running", parent="owner-b", owner="Other")
        Registry("owner-b").finish(other, {"state": "failed"})
        self.finish(directory)
        self.assertEqual(self.run_watch()[0], 0)
        self.assertEqual(self.run_watch(), (2, "no events"))
        self.assertEqual(owner_registry("My task").parent, "owner-a")
        self.assertEqual(owner_registry("owner-b").parent, "owner-b")
        self.assertEqual(self.run_watch(owner="owner-b")[0], 1)
        self.assertEqual(self.run_watch(owner="owner-b"), (2, "no events"))
        self.create(parent="owner-b")
        with self.assertRaisesRegex(ValueError, "ambiguous owner"):
            owner_registry("My task")

    def test_event_after_start_even_if_mcp_reports_it(self):
        directory = self.create()

        def finish():
            self.finish(directory)
            self.registry.reported(directory.name)

        self.action = finish
        self.assertEqual(self.run_watch()[0], 0)

    def test_old_or_reported_completions_and_preexisting_stuck_are_silent(self):
        old = self.create()
        self.finish(old)
        self.registry.update(old, ended_at=self.now - 1801)
        reported = self.create()
        self.finish(reported)
        self.registry.update(reported, ended_at=self.now - 1)
        self.registry.reported(reported.name)
        silent = self.create()
        self.registry.update(silent, started_at=self.now - 1000)
        self.assertEqual(self.run_watch(), (2, "no events"))

    def test_initial_stuck_can_recover_and_then_emit(self):
        directory = self.create()
        self.registry.update(directory, started_at=self.now - 1000)

        def progress():
            if self.elapsed == 1:
                path = directory / "activity.jsonl"
                path.write_text("{}\n")
                os.utime(path, (self.now + 1, self.now + 1))

        self.action = progress
        with patch.dict(os.environ, {"DELEGATE_STUCK_AFTER_S": "2"}):
            self.assertEqual(self.run_watch(timeout=4)[0], 1)

    def test_queue_and_long_tool_predicate(self):
        for state in ("running", "launching", "verifying"):
            self.assertTrue(stuck(Session(state=state), 1000, "claude"))
        self.assertTrue(stuck(Session(state="running", phase="verifying"), 540, "claude"))
        self.assertFalse(stuck(Session(state="done"), 1000, "codex"))
        self.assertFalse(stuck(Session(state="launching", reason="queued: provider busy"), 1000, "codex"))
        directory = self.create(state="launching")
        self.registry.update(directory, started_at=self.now - 10000, reason="queued: provider busy")
        self.assertEqual(self.run_watch(), (2, "no events"))

    def test_batch_is_one_line_and_failure_wins(self):
        first, second = self.create(), self.create()
        self.finish(first)
        self.finish(second, "failed")
        rc, line = self.run_watch()
        self.assertEqual(rc, 1)
        self.assertEqual(len(line.splitlines()), 1)
        self.assertIn(first.name[:8], line)
        self.assertIn(second.name[:8], line)
        self.assertEqual({event.split()[0] for event in line.partition("; then re-run:")[0].split("; ")}, {"done", "failed"})

    def test_cursor_atomic_bounded_and_competing_claims(self):
        rows = [Session(session_id=f"{i:032x}", state="done", ended_at=self.now + i, reported=False) for i in range(CURSOR_CAP + 10)]
        original = atomic_write_json
        writes = []

        def atomic(path: Path, value: Mapping[str, object]):
            original(path, value)
            writes.append(json.loads(path.read_text()))

        with patch("delegate.watch.atomic_write_json", side_effect=atomic), ThreadPoolExecutor(max_workers=2) as pool:

            def claiming(_index: int):
                return claim(self.registry, rows, self.now, self.now + 2000, set())

            results = list(pool.map(claiming, range(2)))
        self.assertEqual(sum(map(len, results)), len(rows))
        self.assertLessEqual(len(writes[-1]["events"]), CURSOR_CAP)
        self.assertLess((self.registry.base / "watch.json").stat().st_size, 100000)
        self.assertEqual(claim(self.registry, rows, self.now, self.now + 2000, set()), [])
        with patch("delegate.watch.atomic_write_json", side_effect=OSError("disk full")), self.assertRaises(OSError):
            claim(self.registry, rows, self.now, self.now + 2000, set())
        self.assertEqual(json.loads((self.registry.base / "watch.json").read_text()), writes[-1])

    def test_invalid_limits_and_cli(self):
        for value in (-1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                watch(timeout=value)
        directory = self.create()
        with patch.dict(os.environ, {"DELEGATE_STUCK_AFTER_S": "nan"}), self.assertRaises(ValueError):
            is_stuck(self.registry.status(directory.name))
        script = Path(__file__).resolve().parents[1] / "src/delegate/server.py"
        result = invoke(
            subprocess.run, [sys.executable, "-B", str(script), "watch", "--timeout", "0"], capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "no events\n")
        self.assertIn("no activity for 12 min", event_line(self.registry.status(directory.name), "stuck", self.now + 720))
