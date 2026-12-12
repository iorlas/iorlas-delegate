"""Hermetic process integration; no installed CLIs, accounts, git or network."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
from any_agent import events
from any_agent.procs import Worker
from any_agent.testing import FakeRun
from stream_proc import ProcessObservation, inspect_process

from delegate import git
from delegate.registry import Registry, Request, identity
from delegate.worker import ActivitySink, execute, outcome, spawn, stop

ROOT = Path(__file__).resolve().parents[2]
FAKE = ROOT / "tests/fakes/fake_agent.py"


def wait_for(fn, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(0.03)
    raise AssertionError("condition not reached")


class Core(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.env = patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "DELEGATE_DATA_DIR": str(self.home / "data"),
                "CLAUDE_CODE_SESSION_ID": "parent_a",
                "PATH": str(self.home / "bin"),
                "XDG_CONFIG_HOME": str(self.home / "config"),
                "XDG_DATA_HOME": str(self.home / "share"),
                "CODEX_HOME": str(self.home / "codex"),
                "PYTHONPATH": str(ROOT / "src"),
            },
            clear=True,
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        (self.home / "bin").mkdir()
        self.exe = self.home / "bin/claude"
        self.cli("normal")
        self.brief = self.home / "brief"
        self.brief.write_text("Do the task.")
        self.request = Request("claude", "requested", "high", str(self.home), str(self.brief), str(self.exe), timeout=8)
        self.registry = Registry()
        self.sessions = []
        self.addCleanup(self.clean_workers)

    def cli(self, scenario):
        self.exe.write_text(
            f"#!{sys.executable}\nimport runpy,sys\nsys.argv = [{str(FAKE)!r}, {scenario!r}]\n"
            f"runpy.run_path({str(FAKE)!r}, run_name='__main__')\n"
        )
        self.exe.chmod(0o700)

    def clean_workers(self):
        for session in self.sessions:
            stop(session)

    def launch(self, request=None):
        session = spawn(request or self.request)
        self.sessions.append(session)
        return session, self.registry.path(session)

    def result(self, directory):
        return wait_for(lambda: self.registry.read(directory, "result.json") if (directory / "result.json").exists() else None)

    def test_spawn_activity_result_and_missing_transcript(self):
        session, directory = self.launch()
        result = self.result(directory)
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["summary"]["text"], "fake answer")
        self.assertTrue(result["transcript"]["unavailable"])
        self.assertIsNone(result["transcript"]["path"])
        state = self.registry.status(session)
        self.assertEqual(state["state"], "done")
        self.assertEqual(state["vendor_ref"], "fake-1")
        self.assertEqual(state["requested_model"], "requested")
        lines = self.registry.activity(session)
        self.assertTrue(lines)
        self.assertTrue(lines[0]["id"].startswith(state["attempt_id"] + ":"))
        self.assertEqual((directory / "brief.txt").read_text(), "Do the task.")
        self.assertNotEqual(state["supervisor"]["pid"], os.getpid())

    def test_activity_cap_does_not_drop_result(self):
        session, directory = self.launch(replace(self.request, activity_cap=1))
        result = self.result(directory)
        self.assertEqual(result["state"], "done")
        self.assertTrue(result["activity_capped"])
        self.assertLessEqual((directory / "activity.jsonl").stat().st_size, 1)
        self.assertEqual(self.registry.activity(session), [])

    def test_parent_isolation_in_same_cwd(self):
        session, directory = self.launch()
        self.result(directory)
        other = Registry("parent_b")
        self.assertEqual(other.list(), [])
        with self.assertRaises(FileNotFoundError):
            other.status(session)
        with self.assertRaises(ValueError):
            other.read(directory, "result.json")
        self.assertEqual(len(self.registry.list()), 1)

    def test_unscoped_default_and_invalid_paths(self):
        os.environ.pop("CLAUDE_CODE_SESSION_ID")
        self.assertEqual(Registry().parent, "unscoped")
        for value in ("../parent_b", "/tmp", "", "a/b"):
            with self.assertRaises(ValueError):
                Registry(value)
        with self.assertRaises(ValueError):
            self.registry.path("../outside")
        base = self.registry.base
        base.mkdir(parents=True)
        (base / "escape").symlink_to(self.home, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.registry.path("escape")

    def test_missing_result_never_done(self):
        directory = self.registry.create(self.request)
        self.registry.update(directory, state="done")
        self.assertEqual(self.registry.status(directory.name)["state"], "unknown")

    def test_outer_registration_failure_forbids_launch(self):
        directory = self.registry.create(self.request)
        with patch("delegate.worker.identity", side_effect=RuntimeError("identity unavailable")), patch("delegate.worker.agent.run") as run:
            with self.assertRaises(RuntimeError):
                execute(directory)
            run.assert_not_called()
        self.assertFalse((directory / "result.json").exists())

    def test_spawn_failure_is_unknown(self):
        with patch("delegate.worker.subprocess.Popen", side_effect=OSError("spawn refused")), self.assertRaises(OSError):
            spawn(self.request)
        self.assertEqual(self.registry.list()[0]["state"], "unknown")

    def test_supervisor_crash_is_unknown_and_worker_can_be_stopped(self):
        self.cli("stall")
        directory = self.registry.create(self.request)
        self.sessions.append(directory.name)
        code = (
            "from pathlib import Path; import os; from delegate.worker import execute, ActivitySink; "
            "ActivitySink.feed = lambda self,event: os._exit(19); execute(Path(" + repr(str(directory)) + "))"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", code],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=dict(os.environ),
        )
        self.assertEqual(proc.wait(timeout=15), 19)
        self.assertFalse((directory / "result.json").exists())
        state = self.registry.status(directory.name)
        with patch("delegate.registry.time.time", return_value=state["dead_since"] + 2):
            state = self.registry.status(directory.name)
        self.assertEqual(state["state"], "interrupted")
        worker = state["worker"]
        self.assertEqual(inspect_process(worker["pid"]).kind, "matching")
        report = stop(directory.name)
        self.assertEqual(report["survivors"], [])
        self.assertNotEqual(inspect_process(worker["pid"]).kind, "matching")

    def test_detached_survives_launcher_exit(self):
        self.cli("slow")
        code = (
            "from delegate.registry import Request; from delegate.worker import spawn; "
            "print(spawn(Request(**" + repr(self.request.__dict__) + ")), flush=True)"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            env=dict(os.environ),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        session = proc.stdout.strip()
        self.sessions.append(session)
        self.assertEqual(self.result(self.registry.path(session))["state"], "done")

    def test_stop_matching_identity_and_no_survivors(self):
        self.cli("stall")
        session, directory = self.launch()
        wait_for(lambda: self.registry.read(directory, "state.json").get("worker"))
        report = stop(session)
        self.assertEqual(report["survivors"], [])
        self.assertFalse(report["uncertain"])
        self.assertEqual(self.result(directory)["state"], "stopped")

    def test_stop_reused_or_unknown_identity_never_signals(self):
        for kind in ("different_process", "unknown", "gone"):
            with self.subTest(kind=kind):
                directory = self.registry.create(self.request)
                self.registry.update(directory, supervisor=identity(os.getpid()))
                with (
                    patch("delegate.worker.observe_owned", return_value=ProcessObservation(kind)),
                    patch("delegate.worker.stop_pid") as signal,
                ):
                    report = stop(directory.name)
                    signal.assert_not_called()
                self.assertEqual(report["uncertain"], kind == "unknown")

    def test_stop_reports_survivors(self):
        directory = self.registry.create(self.request)
        self.registry.update(directory, supervisor=identity(os.getpid()))
        with patch("delegate.worker.stop_pid", return_value=(12345,)):
            report = stop(directory.name)
        self.assertEqual(report["survivors"], [12345])

    def test_stop_before_registration_prevents_run(self):
        directory = self.registry.create(self.request)
        stop(directory.name)
        with patch("delegate.worker.agent.run") as run:
            execute(directory)
            run.assert_not_called()

    def test_torn_activity_tail_and_failed_write(self):
        directory = self.registry.create(self.request)
        sink = ActivitySink(self.registry, directory, "attempt", 4096)
        sink.feed(events.Msg(text="hello", final=True))
        with (directory / "activity.jsonl").open("ab") as output:
            output.write(b'{"k":')
        self.assertEqual(len(self.registry.activity(directory.name)), 1)
        with patch.object(Path, "open", side_effect=OSError("disk full")):
            sink.feed(events.Msg(text="another", final=True))
        self.assertEqual(sink.errors, ["disk full"])

    def reason(self, raw):
        why = outcome(raw)
        assert why is not None
        return why.reason

    def test_summary_stands_and_check_are_respected(self):
        summary = agent.Summary(rc=-15, text="answer", stands=True)
        raw = agent.RunOutcome(rc=-15, summary=summary, stop="answer")
        self.assertIsNone(outcome(raw))
        raw.stop = None
        self.assertEqual(self.reason(raw), "killed")
        summary.check = False
        self.assertIsNone(outcome(raw))
        summary.check = True
        raw.stop, raw.timed_out = "answer", True
        self.assertEqual(self.reason(raw), "timeout")
        summary.vendor = "rate limit exceeded"
        raw.timed_out = False
        self.assertEqual(self.reason(raw), "rate_limited")

    def test_git_metadata_without_git_process(self):
        dot = self.home / ".git"
        dot.mkdir()
        (dot / "HEAD").write_text("ref: refs/heads/main\n")
        refs = dot / "refs/heads"
        refs.mkdir(parents=True)
        (refs / "main").write_text("abc\n")
        before = git.snapshot(str(self.home))
        self.assertEqual(before["head"], "abc")
        self.assertEqual(before["branch"], "refs/heads/main")
        (refs / "main").write_text("def\n")
        self.assertNotEqual(before, git.snapshot(str(self.home)))

    def test_fake_run_records_actual_model_and_cleanup_before_result(self):
        directory = self.registry.create(self.request)
        current = identity(os.getpid())
        summary = agent.Summary(rc=0, text="answer", model="resolved", effort="low", harness_version="v1")
        fake = FakeRun(agent.RunOutcome(summary=summary, worker=Worker(**current)))
        real = agent.ClaudeHarness(env=dict(os.environ))
        with (
            patch("delegate.worker.agent.ClaudeHarness", return_value=real),
            patch("delegate.worker.agent.run", side_effect=lambda h, s, t, k, **kw: fake(h, s, t, k)),
            patch.object(real, "cleanup") as cleanup,
        ):
            execute(directory)
            cleanup.assert_called_once()
        result = self.result(directory)
        self.assertEqual(result["actual_model"], "resolved")
        self.assertEqual(result["actual_effort"], "low")
        self.assertEqual(result["summary"]["res"].get("tokens"), None)
