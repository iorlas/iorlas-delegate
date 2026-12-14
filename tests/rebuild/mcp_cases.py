"""Socket-free, hermetic MCP tests. Native custody is covered separately."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from typing import override
from unittest.mock import patch
from uuid import UUID

import any_agent as agent
from any_agent.readiness import Readiness
from stream_proc import ProcessObservation

from delegate import __main__ as cli
from delegate import console, routing, upgrade, worker
from delegate.process import invoke
from delegate.records import ProcessIdentity, Session
from delegate.registry import Record, Registry, Request, owner_label
from delegate.server import DESCRIPTIONS, Server, ToolResult, describe

ROOT = Path(__file__).resolve().parents[2]
NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}


class MCP(unittest.TestCase):
    @override
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        env = patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "DELEGATE_DATA_DIR": str(self.home / "data"),
                "CLAUDE_CODE_SESSION_ID": "parent_a",
                "PATH": str(self.home / "bin"),
                "XDG_CONFIG_HOME": str(self.home / "config"),
                "CODEX_HOME": str(self.home / "codex"),
                "PYTHONPATH": str(ROOT / "src"),
            },
            clear=True,
        )
        env.start()
        self.addCleanup(env.stop)
        for name, value in [("delegate.registry.identity", NATIVE), ("delegate.registry.observation", "matching")]:
            mock = patch(name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        self.brief = self.home / "brief"
        self.brief.write_text('hostile </script><img src=x onerror=alert(1)> & "')
        self.registry = Registry()
        self.server = Server()
        self.registry.since()
        mock = patch.object(self.server.web, "start", return_value="")
        mock.start()
        self.addCleanup(mock.stop)

    def create(self, parent: str = "parent_a", state: str = "done", title: str = "session"):
        registry = Registry(parent)
        directory = registry.create(Request("claude", "model", "high", str(self.home), str(self.brief), title=title, role="think"))
        registry.update(directory, vendor_ref="vendor-1", launcher=None)
        if state in ("done", "failed", "stopped"):
            registry.finish(directory, {"state": state})
        else:
            registry.update(directory, state=state)
        return registry, directory

    def spawn_fixture(self, request: Request) -> str:
        return self.registry.create(request).name

    def test_each_tool_call_scans_and_reconciles_once(self):
        class CountingRegistry(Registry):
            scans = 0
            reconciliations = 0

            @override
            def list_all(self):
                self.scans += 1
                return super().list_all()

            @override
            def reconcile(self, directory: Path, state: Session):
                self.reconciliations += 1
                return super().reconcile(directory, state)

        self.server.registry = registry = CountingRegistry()
        self.create(state="running")
        for name, args in (
            ("sessions", dict[str, str]()),
            ("sessions", {"scope": "all"}),
            ("sessions", {"scope": "models"}),
            ("invalid", dict[str, str]()),
        ):
            with self.subTest(name=name, args=args), patch("delegate.server.models_text", return_value="models"):
                registry.scans = registry.reconciliations = 0
                self.server.call(name, args)
                self.assertEqual(registry.scans, 1)
                self.assertEqual(registry.reconciliations, 1)

    def test_listing_and_result_shape(self):
        init = self.server.handle({"method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
        self.assertEqual(init["capabilities"], {"tools": {"listChanged": True}})
        self.assertEqual(init["serverInfo"]["version"], json.loads((ROOT / ".claude-plugin/plugin.json").read_text())["version"])
        with patch.object(upgrade, "version", return_value=(9, 8, 7)):
            self.assertEqual(self.server.handle({"method": "initialize"})["serverInfo"]["version"], "9.8.7")
        tools = self.server.handle({"method": "tools/list"})["tools"]
        self.assertEqual({t["name"] for t in tools}, {"run", "sessions", "stop", "resume"})
        self.create()
        result = self.server.call("sessions", {})
        self.assertNotIn("structuredContent", result)
        self.assertEqual(len(result["content"]), 1)
        self.assertIn("Live view: ", result["content"][0]["text"])
        self.assertLess(len(json.dumps(result).encode()), 100000)

    def test_unreported_terminal_states_are_owner_scoped_and_recent(self):
        expected = []
        for state in ("done", "failed", "stopped", "interrupted"):
            scoped, directory = self.create(state=state)
            if state == "interrupted":
                scoped.update(directory, interrupted_at=time.time())
            expected.append(directory.name)
        _, foreign = self.create("parent_b")
        scoped, old = self.create()
        scoped.update(old, ended_at=time.time() - 8 * 86400)
        _, active = self.create(state="running")
        scoped, unknown = self.create(state="unknown")
        scoped.update(unknown, ended_at=time.time())
        self.assertEqual({r["session_id"] for r in self.registry.unreported()}, set(expected))
        self.assertTrue(self.registry.reported(expected[0]))
        self.assertFalse(self.registry.reported(expected[0]))
        self.assertEqual({r["session_id"] for r in self.registry.unreported()}, set(expected[1:]))
        result = self.server.call("stop", {"session": expected[0]})["content"][0]["text"]
        prefix = result.split("Run `sessions` for details.")[0]
        for directory in (foreign, old, active, unknown):
            self.assertNotIn(directory.name[:8], prefix)
            self.assertFalse((directory / "reported").exists())

    def test_first_call_seeds_each_owner_and_only_reports_later_endings(self):
        scoped, old = self.create("first_owner")
        _, running = self.create("first_owner", state="running")
        self.server.registry = scoped
        self.assertFalse((scoped.base / "since").exists())
        text = self.server.call("sessions", {})["content"][0]["text"]
        self.assertNotIn("Finished since you last looked:", text)
        self.assertFalse((old / "reported").exists())
        seeded = float((scoped.base / "since").read_text())
        ended = scoped.status(old.name)["ended_at"]
        self.assertIsNotNone(ended)
        if ended is None:
            self.fail("completed session has no end time")
        self.assertGreater(seeded, ended)
        self.assertLess(scoped.status(running.name)["created_at"], seeded)
        scoped.finish(running, {"state": "done"})
        text = self.server.call("sessions", {})["content"][0]["text"]
        self.assertTrue(text.startswith(f"Finished since you last looked: {running.name[:8]} done"))
        self.assertEqual(scoped.since(), seeded)
        second, old_second = self.create("second_owner")
        self.server.registry = second
        self.assertFalse((second.base / "since").exists())
        text = self.server.call("sessions", {})["content"][0]["text"]
        self.assertNotIn("Finished since you last looked:", text)
        self.assertGreater(second.since(), seeded)
        self.assertFalse((old_second / "reported").exists())
        _, new_second = self.create("second_owner")
        text = self.server.call("sessions", {})["content"][0]["text"]
        self.assertTrue(text.startswith(f"Finished since you last looked: {new_second.name[:8]} done"))

    def test_compact_prefix_caps_each_entry_and_omits_full_answer_and_recovery(self):
        scoped, directory = self.create(title="worker")
        scoped.finish(
            directory,
            {
                "state": "done",
                "summary": {"text": "ANSWER" * 1000},
                "problems": ["long diagnostic " * 100],
                "outcome": {"reason": "read_only", "detail": "long recovery detail " * 100},
            },
        )
        text = self.server.call("sessions", {})["content"][0]["text"]
        prefix, listing = text.split("Run `sessions` for details. ")
        entry = prefix.removeprefix("Finished since you last looked: ").removesuffix(". ")
        self.assertEqual(len(entry), 160)
        self.assertTrue(entry.startswith(f"{directory.name[:8]} done worker (problems: long diagnostic"))
        self.assertTrue(entry.endswith("..."))
        self.assertNotIn("full answer:", prefix)
        self.assertNotIn("Read-only policy", prefix)
        self.assertNotIn("full answer:", listing)
        self.assertNotIn("long recovery detail", listing)
        self.assertIn(f"Sessions:\n{directory.name[:8]} done", listing)
        self.assertEqual(describe(Session(scoped.status(directory.name), problems=[]), compact=True), f"{directory.name[:8]} done worker")

    def test_prefix_caps_and_marks_only_the_five_listed_sessions(self):
        directories = [self.create(title=f"worker {i}")[1] for i in range(7)]
        first = self.server.call("sessions", {})["content"][0]["text"]
        prefix = first.split("Run `sessions` for details.")[0]
        self.assertTrue(prefix.startswith("Finished since you last looked: "))
        self.assertIn(" +2 more", prefix)
        for directory in directories:
            self.assertEqual((directory / "reported").exists(), directory.name[:8] in prefix)
        self.assertEqual(len(self.registry.unreported()), 2)
        second = self.server.call("sessions", {})["content"][0]["text"]
        self.assertIn("Finished since you last looked:", second)
        self.assertEqual(self.registry.unreported(), [])
        self.assertNotIn("Finished since you last looked:", self.server.call("sessions", {})["content"][0]["text"])

    def test_default_sessions_keeps_recent_completion_prefix_and_terse_newest_rows(self):
        scoped, finished = self.create(title="old creation, recent completion")
        scoped.finish(finished, {"state": "done", "summary": {"text": "ANSWER" * 100}, "problems": ["missing tool"]})
        scoped.update(finished, created_at=time.time() - 8 * 86400)
        _, active = self.create(state="running")
        text = self.server.call("sessions", {})["content"][0]["text"]
        prefix, listing = text.split("Run `sessions` for details. ")
        self.assertIn(f"{finished.name[:8]} done old creation, recent completion (problems: missing tool)", prefix)
        self.assertIn(f"Sessions:\n{active.name[:8]} running", listing)
        self.assertNotIn(finished.name[:8], listing)
        self.assertIn("+1 older; scope=all for more", listing)
        self.assertNotIn("ANSWER", listing)
        self.assertTrue((finished / "reported").exists())

    def test_run_reports_previous_completion_but_never_the_new_run(self):
        _, finished = self.create(title="earlier worker")

        def spawn(request: Request):
            directory = self.registry.create(request)
            self.registry.finish(directory, {"state": "done"})
            return directory.name

        with patch("delegate.routing.select", return_value=(routing.CATALOG["luna"],)), patch("delegate.worker.spawn", side_effect=spawn):
            result = self.server.call("run", {"role": "scout", "brief": "go"})
        self.assertFalse(result["isError"], result)
        text = result["content"][0]["text"]
        prefix = text.split("Run `sessions` for details.")[0]
        selected = result["_meta"]["delegate/files"][0]["session"]
        self.assertIn(f"{finished.name[:8]} done earlier worker", prefix)
        self.assertNotIn(selected[:8], prefix)
        self.assertFalse((self.registry.path(selected) / "reported").exists())

    def test_wait_marks_terminal_seen_and_leaves_active_and_unknown_unmarked(self):
        for state in ("done", "failed", "stopped", "interrupted"):
            scoped, directory = self.create(state=state)
            scoped.finish(directory, {"state": state})
            with redirect_stdout(StringIO()):
                cli.wait(directory.name, 0)
            self.assertTrue((directory / "reported").exists())
        _, unknown = self.create(state="unknown")
        with redirect_stdout(StringIO()):
            cli.wait(unknown.name, 0)
        self.assertFalse((unknown / "reported").exists())
        self.assertEqual(self.registry.unreported(), [])

    def test_resume_has_no_reported_marker_and_reports_its_next_completion(self):
        _, original = self.create()
        self.registry.reported(original.name)
        with patch("delegate.worker.spawn", side_effect=self.spawn_fixture):
            result = self.server.call("resume", {"session": original.name})
        self.assertFalse(result["isError"], result)
        selected = result["_meta"]["delegate/files"][0]["session"]
        directory = self.registry.path(selected)
        self.assertFalse((directory / "reported").exists())
        self.assertTrue((original / "reported").exists())
        self.registry.finish(directory, {"state": "done"})
        self.assertEqual([row["session_id"] for row in self.registry.unreported()], [selected])
        self.registry.reported(selected)
        self.registry.reported(selected, clear=True)
        self.assertFalse((directory / "reported").exists())

    def test_concurrent_calls_report_each_completion_once(self):
        _, directory = self.create()
        servers = [self.server, Server()]
        with patch("delegate.web.Manage.start", return_value=""), ThreadPoolExecutor(max_workers=2) as pool:

            def sessions(server: Server) -> ToolResult:
                return server.call("sessions", {})

            results = list(pool.map(sessions, servers))
        prefixes = [result["content"][0]["text"].split("Sessions:")[0] for result in results]
        self.assertEqual(sum("Finished since you last looked:" in prefix for prefix in prefixes), 1)
        self.assertTrue((directory / "reported").exists())

    def test_errors_and_models_scope_also_report_completions(self):
        for name, args in (("run", dict[str, str]()), ("sessions", {"scope": "models"})):
            _, directory = self.create()
            with patch("delegate.harnesses.ready", return_value=(False, "not logged in", Readiness(state="not_ready"))):
                result = self.server.call(name, args)
            self.assertTrue(result["content"][0]["text"].startswith(f"Finished since you last looked: {directory.name[:8]}"))
            self.assertTrue((directory / "reported").exists())

    def test_owner_label_and_notice(self):
        row = {"owner": "", "host": "Codex", "cwd": "/x/repo", "parent_id": "abcdef123"}
        self.assertEqual(owner_label(row), "Codex · repo · abcdef")
        self.assertEqual(owner_label(Session(row, owner="My session")), "My session")
        env = patch.dict("os.environ", {"DELEGATE_NOTIFY": "1"})
        with patch("delegate.worker.invoke") as run, env, patch("sys.platform", "darwin"):
            worker.notify(Session(row, state="done", session_id="s" * 32, title='a"b'))
        self.assertIn("done · Codex · repo · abcdef", run.call_args.args[1][2])

    def test_wait_prints_the_closing_answer_and_run_hands_out_the_command(self):
        _, directory = self.create(state="running")
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.wait(directory.name, 0.2), 2)  # still running after the timeout
        self.assertIn("still running", out.getvalue())
        self.assertFalse((directory / "reported").exists())
        done = {"state": "done", "transcript": {"path": "/x/t.jsonl", "unavailable": None}, "summary": {"text": "ANSWER " * 800}}
        self.registry.finish(directory, done)
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.wait(directory.name, 0), 0)
        text = out.getvalue()
        self.assertIn(f"{directory.name} done claude/model", text)
        self.assertIn("ANSWER ANSWER", text)
        self.assertIn("[cut at 4000 characters]", text)
        self.assertIn("full record: /x/t.jsonl", text)
        full_answer = f"full answer: {directory / 'result.json'}"
        self.assertIn(full_answer, text)
        self.assertIn(full_answer, describe(self.registry.status(directory.name)))
        _, failed = self.create(state="failed")
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.wait(failed.name, 0), 1)
        spawn = patch("delegate.worker.spawn", side_effect=self.spawn_fixture)
        with patch("delegate.routing.select", return_value=(routing.CATALOG["luna"],)), spawn:
            result = self.server.call("run", {"role": "scout", "brief": "go"})
        self.assertFalse(result["isError"], result)
        notify = result["content"][0]["text"].split("Notify: ")[1].splitlines()[0]
        command = shlex.split(notify)
        self.assertEqual(command, [sys.executable, "-B", str(ROOT / "src/delegate/server.py"), "wait", command[-1]])
        self.assertTrue((self.registry.path(command[-1]) / "request.json").is_file())

    def test_read_only_recovery_is_identical_in_describe_and_notify(self):
        _, directory = self.create(state="failed")
        detail = "output redirection or command substitution"
        self.registry.finish(
            directory,
            {
                "state": "failed",
                "outcome": {"reason": "read_only", "detail": detail},
                "problems": ["partial work possible"],
                "summary": {"text": "partial answer"},
            },
        )
        recovery = (
            f"Read-only policy stopped this run: {detail}. Commands may already have executed. "
            "For an authorized file write, start a new run with role=build and inspect partial work first. "
            "For analysis, request final text. Plain resume keeps the same restriction."
        )
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(cli.wait(directory.name, 0), 1)
        for text in (output.getvalue(), describe(self.registry.status(directory.name))):
            self.assertIn(recovery, text)
            self.assertIn("read_only", text)
            self.assertIn(detail, text)
            self.assertIn("problems: partial work possible", text)

    def test_full_answer_path_is_only_shown_for_long_done_answers(self):
        _, directory = self.create()
        for state, length in (("done", 4000), ("done", 4001), ("failed", 4001)):
            self.registry.finish(directory, {"state": state, "summary": {"text": "x" * length}})
            output = StringIO()
            with redirect_stdout(output):
                cli.wait(directory.name, 0)
            for text in (output.getvalue(), describe(self.registry.status(directory.name))):
                self.assertEqual("full answer: " in text, state == "done" and length > 4000)

    def test_notify_quotes_the_project_interpreter_and_script(self):
        _, directory = self.create(state="running")
        interpreter = str(self.home / "env with 'quotes'/bin/python")
        script = self.home / "plugin with 'quotes'/src/delegate/server.py"
        with (
            patch("delegate.server.sys.executable", interpreter),
            patch("delegate.server.__file__", str(script)),
            patch("delegate.watch_state.__file__", str(script.with_name("watch_state.py"))),
            patch.object(self.server, "perform", return_value=(directory.name, "Started")),
        ):
            result = self.server.call("run", {"role": "scout", "brief": "go"})
        notify = result["content"][0]["text"].split("Notify: ")[1].splitlines()[0]
        self.assertEqual(shlex.split(notify), [interpreter, "-B", str(script.resolve()), "wait", directory.name])
        text = result["content"][0]["text"]
        self.assertEqual(text.count("WARNING: no watch armed, 1 active: "), 1)
        command = text.split("WARNING: no watch armed, 1 active: ")[1]
        self.assertEqual(shlex.split(command), [interpreter, "-B", str(script.resolve()), "watch", "--owner", self.registry.parent])

    def test_wait_uses_registry_grace_for_a_late_result(self):
        _, directory = self.create(state="running")
        done = {"state": "done", "transcript": {"path": "/x/t.jsonl", "unavailable": None}, "summary": {"text": "LATE ANSWER"}}

        def land(_seconds):  # the worker's own result arrives while wait is still in doubt
            self.registry.finish(directory, done)

        out = StringIO()
        with (
            patch("delegate.registry.observation", return_value="gone"),
            patch("delegate.__main__.time.sleep", side_effect=land),
            redirect_stdout(out),
        ):
            self.assertEqual(cli.wait(directory.name, 0), 0)
        self.assertIn("LATE ANSWER", out.getvalue())

    def test_models_scope_lists_the_catalog_and_descriptions_carry_the_notify_rule(self):
        with patch("delegate.harnesses.ready", return_value=(False, "not logged in", Readiness(state="not_ready"))):
            result = self.server.call("sessions", {"scope": "models"})
        text = result["content"][0]["text"]
        self.assertIn("sol = codex/gpt-6.1-sol (mid/high; not logged in)", text)
        self.assertIn("Any other: harness:model-id", text)
        self.assertIn("high=[sol,opus,astra,fable]", text)
        for name, mode in routing.SANDBOX.items():
            self.assertIn(f"{name}: {mode}", text)
        self.assertIn("Notify", DESCRIPTIONS["run"])
        self.assertEqual(
            DESCRIPTIONS["run"],
            (
                "scout=find facts; think=analyze/plan/review; both return text only. build=write any file, even reports. "
                "Set model only if user-named. Pass cwd and owner. Show Live view; run Notify in background for completion. "
                "Workers must not run git mutations."
            ),
        )
        tools = self.server.handle({"method": "tools/list"})["tools"]
        self.assertEqual(tools[0]["inputSchema"]["properties"]["role"]["enum"], ["scout", "build", "think"])
        self.assertIn("think=analyze/plan/review", DESCRIPTIONS["run"])

    def test_models_scope_uses_local_overrides_and_model_specific_readiness(self):
        config = self.home / "config" / "delegate" / "models.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"tiers": {"high": ["astra", "sol"]}, "sandbox": {"codex": "sandboxed"}}))

        def fake(h: str, m: str, e: dict[str, str]):
            return m == "gpt-6.3-astra", "" if m == "gpt-6.3-astra" else "no login", Readiness(state="ready", executable="/x")

        with patch("delegate.harnesses.ready", side_effect=fake):
            result = self.server.call("sessions", {"scope": "models"})
        text = result["content"][0]["text"]
        self.assertIn("high=[astra,sol]", text)
        self.assertIn("codex: sandboxed", text)
        self.assertIn("astra = codex/gpt-6.3-astra (high; ready)", text)
        self.assertIn("sol = codex/gpt-6.1-sol (mid/high; no login)", text)
        self.assertIn("opus = claude/claude-opus-5-5 (unavailable; no login)", text)

    def test_scoping_and_cross_parent_stop(self):
        _, a = self.create()
        _, b = self.create("parent_b")
        for scope, expected in [("this", {a.name}), ("all", {a.name, b.name})]:
            result = self.server.call("sessions", {"scope": scope})
            self.assertEqual({f["session"] for f in result["_meta"]["delegate/files"]}, expected)
            text = result["content"][0]["text"]
            self.assertIn(a.name[:8], text)
            self.assertEqual(b.name[:8] in text, scope == "all")
            self.assertIn(b.name, {r["session_id"] for r in console.Data(Registry("parent_a")).overview()["rows"]})
        with (
            patch("delegate.worker.observe_owned", return_value=ProcessObservation("different_process")),
            patch("delegate.worker.stop_pid") as signal,
        ):
            result = self.server.call("stop", {"session": b.name})
        self.assertFalse(result["isError"])
        signal.assert_not_called()
        scoped = Registry("parent_b")
        self.assertTrue(scoped.read(b, "state.json")["stop_requested"])

    def test_run_explicit_inputs_and_temporary_brief(self):
        captured = []

        def spawn(request: Request):
            captured.append((request, Path(request.brief).read_text()))
            return worker_stub(request)

        def worker_stub(request: Request):
            directory = self.registry.create(request)
            return directory.name

        args = {"brief": self.brief.read_text(), "role": "scout", "model": "codex:explicit", "title": "my title"}
        with (
            patch("delegate.worker.spawn", side_effect=spawn),
            patch("delegate.harnesses.ready", return_value=(True, "", Readiness(state="ready", executable="/x"))),
        ):
            result = self.server.call("run", args)
        self.assertFalse(result["isError"])
        request, brief = captured[0]
        self.assertEqual((request.model, request.effort, brief), ("explicit", "low", args["brief"]))
        self.assertFalse(Path(request.brief).exists())
        for invalid in ({"model": "Sol"}, dict(args, unknown="value"), dict(args, role="nobody"), dict(args, model="")):
            with patch("delegate.worker.spawn") as spawn:
                self.assertTrue(self.server.call("run", invalid)["isError"])
                spawn.assert_not_called()

    def test_page_failure_preserves_run_and_stop(self):
        with (
            patch.object(self.server.web, "start", side_effect=RuntimeError("port busy")),
            patch("delegate.harnesses.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))),
            patch("delegate.worker.spawn", side_effect=self.spawn_fixture),
        ):
            result = self.server.call("run", {"brief": "fixture", "role": "scout"})
            self.assertFalse(result["isError"], result)
            self.assertIn("Live view unavailable: port busy", result["content"][0]["text"])
            self.assertIn("Notify:", result["content"][0]["text"])
            session = result["_meta"]["delegate/files"][0]["session"]
            with patch("delegate.worker.stop", return_value={"survivors": [], "uncertain": False}) as stop:
                result = self.server.call("stop", {"session": session})
            stop.assert_called_once_with(session)
            self.assertFalse(result["isError"], result)
            self.assertIn("Live view unavailable: port busy", result["content"][0]["text"])

    def test_resume_refuses_matching_finalizing_supervisor(self):
        registry, directory = self.create(state="done")
        registry.update(directory, supervisor=NATIVE)
        with patch.object(self.server, "launch") as launch, patch("delegate.server.observation", return_value="matching"):
            result = self.server.call("resume", {"session": directory.name})
        self.assertTrue(result["isError"])
        self.assertIn("supervisor still finalizing", result["content"][0]["text"])
        launch.assert_not_called()

    def test_short_ids_work_for_inspect_stop_and_resume_across_parents(self):
        _, directory = self.create("parent_b")
        for session in (directory.name[:8], directory.name[:12], directory.name):
            with self.subTest(session=session):
                inspected = self.server.call("sessions", {"session": session})
                self.assertFalse(inspected["isError"], inspected)
                self.assertIn(directory.name, inspected["content"][0]["text"])
                self.assertEqual([r["session"] for r in inspected["_meta"]["delegate/files"]], [directory.name])
                with patch("delegate.worker.stop", return_value={"survivors": [], "uncertain": False}) as stop:
                    stopped = self.server.call("stop", {"session": session})
                self.assertFalse(stopped["isError"], stopped)
                stop.assert_called_once_with(directory.name)

        def launch_fixture(request: Request, text: str) -> str:
            return self.spawn_fixture(request)

        with patch.object(self.server, "launch", side_effect=launch_fixture) as launch:
            resumed = self.server.call("resume", {"session": directory.name[:8]})
        self.assertFalse(resumed["isError"], resumed)
        self.assertEqual(launch.call_args.args[0].resume, "vendor-1")

    def test_short_ids_reject_ambiguity_unknown_and_too_short(self):
        ids = ["12345678" + "a" * 24, "12345678" + "b" * 24]
        for parent, session in zip(("parent_a", "parent_b"), ids, strict=True):
            with patch("delegate.registry.uuid.uuid4", return_value=UUID(session)):
                self.create(parent)
        with patch.object(self.server, "launch") as launch, patch("delegate.worker.stop") as stop:
            for tool in ("sessions", "stop", "resume"):
                for session in ("12345678", "87654321", "1234567"):
                    with self.subTest(tool=tool, session=session):
                        result = self.server.call(tool, {"session": session})
                        self.assertTrue(result["isError"], result)
                        text = result["content"][0]["text"]
                        if session == "12345678":
                            self.assertIn("ambiguous session id", text)
                            for full in ids:
                                self.assertIn(full, text)
                        else:
                            self.assertIn("session not found", text)
            launch.assert_not_called()
            stop.assert_not_called()
        for full in ids:
            self.assertEqual(self.registry.locate(full)[1].name, full)

    def test_resume_refuses_surviving_worker_after_supervisor_dies(self):
        registry, directory = self.create(state="running")
        survivor: ProcessIdentity = {**NATIVE, "pid": NATIVE["pid"] + 1}
        registry.update(directory, supervisor=NATIVE, worker=survivor, dead_since=0)

        def observe(raw: ProcessIdentity | None) -> str:
            return "matching" if raw == survivor else "gone"

        with (
            patch("delegate.registry.observation", side_effect=observe),
            patch("delegate.server.observation", side_effect=observe),
            patch.object(self.server, "launch") as launch,
        ):
            self.assertEqual(registry.status(directory.name)["state"], "interrupted")
            result = self.server.call("resume", {"session": directory.name})
        self.assertTrue(result["isError"])
        self.assertIn("worker still active or identity unknown", result["content"][0]["text"])
        launch.assert_not_called()

    def test_resume_retains_reference_and_rejects_active_duplicate(self):
        scoped, directory = self.create("parent_b", "interrupted")
        saved = scoped.read(directory, "request.json")
        scoped.put(directory, "request.json", dict(saved, owner="Previous conversation", fallback=[["codex", "other-model"]]))

        def launch_fixture(request: Request, text: str) -> str:
            return self.registry.create(request.__class__(**(request.__dict__ | {"brief": str(self.brief)}))).name

        with (
            patch.object(self.server, "launch", side_effect=launch_fixture) as launch,
            patch("delegate.routing.select", side_effect=AssertionError("resume must not reroute")),
        ):
            result = self.server.call("resume", {"session": directory.name, "brief": "continue here"})
        self.assertFalse(result["isError"])
        request, text = launch.call_args.args
        self.assertEqual((request.resume, text), ("vendor-1", f"Original brief: {directory / 'brief.txt'}\ncontinue here"))
        self.assertEqual((request.harness, request.model, request.effort), ("claude", "model", "high"))
        self.assertEqual((request.role, request.fallback), ("think", ()))
        self.assertEqual(request.owner, "")
        _, active = self.create(state="running")
        with patch.object(self.server, "launch") as launch:
            self.assertTrue(self.server.call("resume", {"session": active.name})["isError"])
            launch.assert_not_called()

    def test_resume_admission_serializes_duplicate_requests(self):
        _, original = self.create(state="interrupted")

        def launch(request: Request, text: str):
            directory = self.registry.create(request.__class__(**(request.__dict__ | {"brief": str(self.brief)})))
            return directory.name

        with patch.object(self.server, "launch", side_effect=launch) as launching:
            first = self.server.call("resume", {"session": original.name})
            second = self.server.call("resume", {"session": original.name})
        self.assertFalse(first["isError"])
        self.assertTrue(second["isError"])
        self.assertEqual(launching.call_count, 1)
        new_id = first["_meta"]["delegate/files"][0]["session"]
        self.assertEqual(self.registry.read(self.registry.path(new_id), "state.json")["vendor_ref"], "vendor-1")

    def test_resume_refuses_a_duplicate_created_after_the_snapshot(self):
        scoped, original = self.create(state="interrupted")
        rows = self.registry.list_all()
        _, active = self.create(state="running")
        scoped.update(original, resumed_by=active.name)
        with patch.object(self.server, "launch") as launch:
            with self.assertRaisesRegex(ValueError, "previous resume is still active or unknown"):
                self.server.resume({"session": original.name}, rows)
            launch.assert_not_called()

    def test_resume_is_forwarded_to_real_harness_launch_spec(self):
        request = Request("claude", "model", "high", str(self.home), str(self.brief), resume="saved-vendor")
        directory = self.registry.create(request)
        real = agent.ClaudeHarness(env=dict(os.environ))
        original = real.launch_spec
        seen = []

        def spec(inputs: agent.LaunchInputs):
            seen.append(original(inputs))
            self.assertEqual(inputs.resume, "saved-vendor")
            return seen[-1]

        with (
            patch("delegate.harnesses.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/claude"))),
            patch("delegate.worker.identity", return_value=NATIVE),
            patch("delegate.worker.agent.ClaudeHarness", return_value=real),
            patch.object(real, "launch_spec", side_effect=spec),
            patch("delegate.worker.agent.run", return_value=agent.RunOutcome(rc=0, summary=agent.Summary(rc=0))),
        ):
            worker.execute(directory)
        self.assertIn("saved-vendor", seen[0].argv)
        self.assertIn("--resume", seen[0].argv)

    def test_role_run_and_transcript_result_include_parent(self):
        captured = []

        def spawn(request: Request):
            captured.append(request)
            return self.registry.create(request).name

        with (
            patch("delegate.routing.select", return_value=(routing.CATALOG["sol"], routing.CATALOG["opus"])),
            patch("delegate.worker.spawn", side_effect=spawn),
        ):
            result = self.server.call("run", {"role": "think", "brief": "analyze this"})
        self.assertFalse(result["isError"])
        self.assertEqual(captured[0].model, "gpt-6.1-sol")
        self.assertEqual(captured[0].effort, "high")
        self.assertEqual(captured[0].fallback, (routing.CATALOG["opus"],))
        files = result["_meta"]["delegate/files"]
        self.assertEqual(files[0]["parent_id"], "parent_a")
        self.assertIn(files[0]["session"], result["content"][0]["text"])
        self.assertNotIn("Parent:", result["content"][0]["text"])
        directory = self.registry.path(files[0]["session"])
        transcript = directory / "transcript.jsonl"
        transcript.write_text("vendor transcript")
        self.registry.finish(directory, {"state": "done", "transcript": {"path": str(transcript), "unavailable": None}})
        result = self.server.call("sessions", {})
        self.assertNotIn(str(transcript), result["content"][0]["text"])
        self.assertEqual(result["_meta"]["delegate/files"][0]["transcript"]["path"], str(transcript))

    def test_scripted_stdio_without_listener_or_native_identity(self):
        # Explicit fixtures for this transport test; process custody uses no such patches.
        bootstrap = f"""import sys
from unittest.mock import patch
from delegate.server import ToolResult, main
from delegate.records import Session, Outcome
from delegate.registry import Registry
from delegate import worker
real=worker.spawn
from any_agent.readiness import Readiness
def fake(request):
 return Registry().create(request).name
with patch('delegate.registry.identity',return_value={NATIVE!r}), patch('delegate.registry.observation',return_value='matching'), \\
     patch('delegate.web.Manage.start',return_value=''), patch('delegate.worker.spawn',side_effect=fake), \\
     patch('delegate.harnesses.ready',return_value=(True,'',Readiness(state="ready", executable='/x'))):
 main()
"""
        proc = invoke(
            subprocess.Popen,
            [sys.executable, "-B", "-c", bootstrap],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        stdin, stdout, stderr = proc.stdin, proc.stdout, proc.stderr
        if not (stdin and stdout and stderr):
            raise AssertionError

        def call(method: str, params: Record | None = None):
            stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n")
            stdin.flush()
            return json.loads(stdout.readline())["result"]

        self.assertIn("serverInfo", call("initialize"))
        self.assertEqual(len(call("tools/list")["tools"]), 4)
        result = call("tools/call", {"name": "run", "arguments": {"brief": "do work", "role": "scout", "model": "claude:fake"}})
        session = result["_meta"]["delegate/files"][0]["session"]
        for scope in ("all", "this"):
            self.assertIn(session[:8], call("tools/call", {"name": "sessions", "arguments": {"scope": scope}})["content"][0]["text"])
        self.assertFalse(call("tools/call", {"name": "stop", "arguments": {"session": session}})["isError"])
        stdin.close()
        self.assertEqual(proc.wait(timeout=5), 0, stderr.read())
        stdout.close()
        stderr.close()
