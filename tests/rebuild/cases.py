"""Hermetic process integration; no installed CLIs, accounts, git or network."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from typing import override
from unittest.mock import patch

import any_agent as agent
from any_agent import events
from any_agent.procs import Worker
from any_agent.testing import FakeRun
from hermetic import HANG_CAP, wait_for
from sessions import session_record
from stream_proc import ProcessObservation, inspect_process

from delegate import git, policy
from delegate.process import invoke
from delegate.registry import Registry, Request, identity
from delegate.worker import ActivitySink, attempt_result, execute, spawn, stop

ROOT = Path(__file__).resolve().parents[2]
FAKE = ROOT / "tests/fakes/fake_agent.py"


class Core(unittest.TestCase):
    @override
    def setUp(self):
        self.home = Path.home()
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
        self.request = Request("claude", "requested", "high", str(self.home), str(self.brief), str(self.exe), timeout=HANG_CAP)
        self.registry = Registry()
        self.sessions = []
        self.addCleanup(self.clean_workers)

    def cli(self, scenario: str):
        self.exe.write_text(
            f"#!{sys.executable} -S\nimport runpy,sys\nsys.path.insert(0, {str(ROOT / 'tests')!r})\n"
            f"sys.argv = [{str(FAKE)!r}, {scenario!r}]\n"
            f"runpy.run_path({str(FAKE)!r}, run_name='__main__')\n"
        )
        self.exe.chmod(0o700)

    def clean_workers(self):
        for session in self.sessions:
            stop(session)

    def launch(self, request: Request | None = None):
        session = spawn(request or self.request)
        self.sessions.append(session)
        return session, self.registry.path(session)

    def result(self, directory: Path):
        return wait_for(lambda: self.registry.read(directory, "result.json") if (directory / "result.json").exists() else None)

    def test_spawn_activity_result_and_missing_transcript(self):
        session, directory = self.launch()
        result = self.result(directory)
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertEqual(result["result"]["summary"]["text"], "fake answer")
        self.assertTrue(result["result"]["transcript"]["unavailable"])
        self.assertIsNone(result["result"]["transcript"]["path"])
        state = self.registry.status(session)
        self.assertEqual(state["liveness"]["state"], "done")
        self.assertEqual(state["result"]["vendor_ref"], "fake-1")
        self.assertEqual(state["launch"]["model"], "requested")
        lines = self.registry.activity(session)
        self.assertTrue(lines)
        self.assertTrue(str(lines[0]["id"]).startswith(state["liveness"]["attempt_id"] + ":"))
        self.assertEqual((directory / "brief.txt").read_text(), "Do the task.")
        supervisor = state["liveness"]["supervisor"]
        if supervisor is None:
            self.fail("running session must have a supervisor")
        self.assertNotEqual(supervisor["pid"], os.getpid())

    def test_activity_cap_does_not_drop_result(self):
        session, directory = self.launch(replace(self.request, activity_cap=1))
        result = self.result(directory)
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertTrue(result["result"]["activity_capped"])
        self.assertLessEqual((directory / "activity.jsonl").stat().st_size, 1)
        self.assertEqual(self.registry.activity(session), [])

    def test_launcher_environment_never_reaches_supervisor_or_worker(self):
        names = ("UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT", "UV_CACHE_DIR")
        script = self.exe.read_text().splitlines()
        script.insert(1, f"import os; assert not set({names!r}) & os.environ.keys()")
        self.exe.write_text("\n".join(script) + "\n")
        with (
            patch.dict(os.environ, dict.fromkeys(names, "/launcher-only")),
            patch("delegate.worker.subprocess.Popen", wraps=subprocess.Popen) as popen,
        ):
            _, directory = self.launch()
            self.assertFalse(set(names) & popen.call_args.kwargs["env"].keys())
            self.assertEqual(self.result(directory)["liveness"]["state"], "done")

    def test_entry_imports_clear_launcher_environment_before_other_children(self):
        for module in ("delegate.server", "delegate.worker"):
            with self.subTest(module=module):
                run = invoke(
                    subprocess.run,
                    [
                        sys.executable,
                        "-B",
                        "-c",
                        f"import {module}; import os; assert not any(k.startswith('UV_') or k == 'VIRTUAL_ENV' for k in os.environ)",
                    ],
                    env=dict(os.environ, UV_PROJECT_ENVIRONMENT="/launcher-only", VIRTUAL_ENV="/launcher-only", UV_CACHE_DIR="/uv"),
                    capture_output=True,
                    text=True,
                    timeout=HANG_CAP,
                )
                self.assertEqual(run.returncode, 0, run.stderr)

    def test_direct_execute_scrubs_launcher_environment(self):
        directory = self.registry.create(self.request)
        real = agent.ClaudeHarness(env=dict(os.environ))
        with (
            patch.dict(os.environ, UV_PROJECT_ENVIRONMENT="/launcher-only", VIRTUAL_ENV="/launcher-only"),
            patch("delegate.harnesses.Adapter.make", return_value=real),
            patch.object(real, "launch_spec", wraps=real.launch_spec) as launch,
        ):
            execute(directory)
        self.assertNotIn("UV_PROJECT_ENVIRONMENT", launch.call_args.args[0].env)
        self.assertNotIn("VIRTUAL_ENV", launch.call_args.args[0].env)
        self.assertEqual(self.result(directory)["liveness"]["state"], "done")

    def test_mise_trust_reaches_fake_agent_only_at_selected_cwd(self):
        root = self.home / "selected"
        root.mkdir()
        dot = self.home / "main/.git/worktrees/selected"
        dot.mkdir(parents=True)
        (root / ".git").write_text(f"gitdir: {dot}\n")
        (dot / "commondir").write_text("../..\n")
        (dot / "gitdir").write_text(str(root / ".git"))
        config = root / ".config/mise.toml"
        config.parent.mkdir()
        config.write_text("[tools]\n")
        script = self.exe.read_text().splitlines()
        script.insert(1, f"import os; assert os.environ['MISE_TRUSTED_CONFIG_PATHS'] == {str(config.resolve())!r}")
        self.exe.write_text("\n".join(script) + "\n")
        _, directory = self.launch(replace(self.request, cwd=str(root)))
        self.assertEqual(self.result(directory)["liveness"]["state"], "done")
        self.assertNotIn("MISE_TRUSTED_CONFIG_PATHS", os.environ)

    def test_post_processing_failure_keeps_finished_answer(self):
        message = json.dumps(
            {
                "type": "assistant",
                "message": {
                    "stop_reason": "end_turn",
                    "content": [{"type": "text", "text": "fake answer"}],
                },
            }
        )
        result_event = json.dumps({"type": "result", "result": "fake answer", "is_error": False})
        self.exe.write_text(
            f"#!{sys.executable}\nimport sys\nsys.stdin.read()\nprint({message!r}, flush=True)\nprint({result_event!r}, flush=True)\n"
        )
        for stage in ("export", "summary", "transcript", "cleanup"):
            with self.subTest(stage=stage):
                directory = self.registry.create(replace(self.request, activity_cap=1))
                real = agent.ClaudeHarness(env=dict(os.environ))
                with (
                    patch("delegate.harnesses.Adapter.make", return_value=real),
                    patch.object(real, stage, side_effect=ImportError("vendor unavailable")),
                ):
                    execute(directory)
                result = self.result(directory)
                self.assertEqual(result["liveness"]["state"], "done")
                self.assertEqual(result["result"]["summary"]["text"], "fake answer")
                self.assertIn("post-processing failed: vendor unavailable", result["result"]["problems"])
                self.assertEqual(
                    result["result"]["attempt_problems"],
                    [
                        {
                            "stage": stage,
                            "type": "ImportError",
                            "error": "vendor unavailable",
                        }
                    ],
                )
                self.assertNotEqual(result["result"]["transcript"]["unavailable"], "run did not finish")
                self.assertEqual(self.registry.status(directory.name)["result"]["answer_preview"], "fake answer")

    def test_summary_failure_without_final_answer_stays_failed(self):
        self.exe.write_text(f"#!{sys.executable}\nimport sys\nsys.stdin.read()\n")
        directory = self.registry.create(self.request)
        real = agent.ClaudeHarness(env=dict(os.environ))
        with (
            patch("delegate.harnesses.Adapter.make", return_value=real),
            patch.object(real, "summary", side_effect=ImportError("vendor unavailable")),
        ):
            execute(directory)
        result = self.result(directory)
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertEqual(result["result"]["summary"]["rc"], 0)
        self.assertIn("post-processing failed: vendor unavailable", result["result"]["problems"])
        self.assertEqual(len(result["result"]["attempts"]), 1)
        attempt = result["result"]["attempts"][0]
        persisted = self.registry.read(directory, "attempt-" + attempt["liveness"]["attempt_id"] + ".json")
        for record in (result, attempt, persisted):
            self.assertEqual(record["result"]["summary"]["rc"], 0)
            self.assertEqual(record["result"]["summary"]["text"], "")
            self.assertEqual(
                record["result"]["attempt_problems"],
                [
                    {
                        "stage": "summary",
                        "type": "ImportError",
                        "error": "vendor unavailable",
                    }
                ],
            )

    def test_attempt_summary_requires_answer_or_execution_evidence(self):
        for summary, present in (
            (agent.Summary(), False),
            (agent.Summary(rc=0), True),
            (agent.Summary(tail="partial output"), True),
            (agent.Summary(res={"ref": "vendor-session"}), True),
            (agent.Summary(res={"tokens": {"in": 0, "out": 7}}), True),
        ):
            with self.subTest(summary=summary):
                final = agent.AttemptResult(
                    outcome=agent.AttemptOutcome(state="failed", reason="summary"),
                    summary=summary,
                    raw=agent.RunOutcome(summary=summary),
                    problems=(agent.AttemptProblem(stage="summary", error=ImportError("vendor unavailable")),),
                )
                result = attempt_result(final, policy.Filter(read_only=False), "", "codex")
                self.assertEqual("summary" in result["result"], present)
                self.assertEqual(result["liveness"]["state"], "failed")
                self.assertEqual(result["result"]["attempt_problems"][0]["stage"], "summary")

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
        for value in ("../parent_b", tempfile.gettempdir(), "", "a/b"):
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
        self.registry.update(directory, **session_record(state="done"))
        self.assertEqual(self.registry.status(directory.name)["liveness"]["state"], "unknown")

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
        self.assertEqual(self.registry.list()[0]["liveness"]["state"], "unknown")

    def test_supervisor_crash_is_unknown_and_worker_can_be_stopped(self):
        self.cli("stall")
        directory = self.registry.create(self.request)
        self.sessions.append(directory.name)
        code = (
            "from pathlib import Path; import os; from delegate.worker import execute, ActivitySink; "
            "ActivitySink.feed = lambda self,event: os._exit(19); execute(Path(" + repr(str(directory)) + "))"
        )
        proc = invoke(
            subprocess.Popen,
            [sys.executable, "-c", code],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=dict(os.environ),
        )
        self.assertEqual(proc.wait(timeout=HANG_CAP), 19)
        self.assertFalse((directory / "result.json").exists())
        state = self.registry.status(directory.name)
        with patch("delegate.registry.time.time", return_value=state["liveness"]["dead_since"] + 2):
            state = self.registry.status(directory.name)
        self.assertEqual(state["liveness"]["state"], "interrupted")
        worker = state["liveness"]["worker"]
        if worker is None:
            self.fail("running session must have a worker")
        self.assertEqual(inspect_process(worker["pid"]).kind, "matching")
        report = stop(directory.name)
        self.assertEqual(report["survivors"], [])
        self.assertNotEqual(inspect_process(worker["pid"]).kind, "matching")

    def test_detached_survives_launcher_exit(self):
        self.cli("held")
        code = (
            "from delegate.registry import Request; from delegate.worker import spawn; "
            "print(spawn(Request(**" + repr(self.request.__dict__) + ")), flush=True)"
        )
        proc = invoke(
            subprocess.run,
            [sys.executable, "-c", code],
            env=dict(os.environ),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=HANG_CAP,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        (self.home / "go").touch()
        session = proc.stdout.strip()
        self.sessions.append(session)
        self.assertEqual(self.result(self.registry.path(session))["liveness"]["state"], "done")

    def test_stop_matching_identity_and_no_survivors(self):
        self.cli("stall")
        session, directory = self.launch()
        wait_for(lambda: self.registry.read(directory, "state.json")["liveness"].get("worker"))
        report = stop(session)
        self.assertEqual(report["survivors"], [])
        self.assertFalse(report["uncertain"])
        self.assertEqual(self.result(directory)["liveness"]["state"], "stopped")

    def test_stop_reused_or_unknown_identity_never_signals(self):
        for kind in ("different_process", "unknown", "gone"):
            with self.subTest(kind=kind):
                directory = self.registry.create(self.request)
                self.registry.update(directory, **session_record(supervisor=identity(os.getpid())))
                with (
                    patch("delegate.worker.observe_owned", return_value=ProcessObservation(kind)),
                    patch("delegate.worker.stop_pid") as signal,
                ):
                    report = stop(directory.name)
                    signal.assert_not_called()
                self.assertEqual(report["uncertain"], kind == "unknown")

    def test_stop_reports_survivors(self):
        directory = self.registry.create(self.request)
        self.registry.update(directory, **session_record(supervisor=identity(os.getpid())))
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

    def reason(self, raw: agent.RunOutcome):
        why = agent.attempt_outcome(raw).classification
        if why is None:
            raise AssertionError
        return why.reason

    def test_summary_stands_and_check_are_respected(self):
        summary = agent.Summary(rc=-15, text="answer", stands=True)
        raw = agent.RunOutcome(rc=-15, summary=summary, stop="answer")
        self.assertIsNone(agent.attempt_outcome(raw).classification)
        raw.stop = None
        self.assertEqual(self.reason(raw), "killed")
        summary.check = False
        self.assertIsNone(agent.attempt_outcome(raw).classification)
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
        fake = FakeRun(
            agent.RunOutcome(
                summary=summary, worker=Worker(pid=current["pid"], pgid=current["pgid"], start=current["start"], boot=current["boot"])
            )
        )
        real = agent.ClaudeHarness(env=dict(os.environ))

        def run(h: agent.Harness, s: agent.LaunchSpec, t: float, k: agent.RunHooks, **kw: object):
            return fake(h, s, t, k)

        with (
            patch("delegate.harnesses.Adapter.make", return_value=real),
            patch("delegate.worker.agent.run", side_effect=run),
            patch.object(real, "cleanup") as cleanup,
        ):
            execute(directory)
            cleanup.assert_called_once()
        result = self.result(directory)
        self.assertEqual(result["result"]["actual_model"], "resolved")
        self.assertEqual(result["result"]["actual_effort"], "low")
        self.assertEqual(result["result"]["summary"]["res"].get("tokens"), None)
