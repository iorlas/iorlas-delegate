"""Socket-free, hermetic MCP tests. Native custody is covered separately."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import override
from unittest.mock import patch
from uuid import UUID

import any_agent as agent
from any_agent.readiness import Readiness
from hermetic import HANG_CAP, wait_for
from sessions import session_record
from stream_proc import ProcessObservation
from verb_cli.testing import assert_help_tree

from delegate import console, routing, upgrade, worker
from delegate.__main__ import main, parser
from delegate.process import invoke
from delegate.records import ProcessIdentity, Session
from delegate.registry import Record, Registry, Request, owner_label
from delegate.server import VERBS, Server, describe
from delegate.stdio import TASKS, response
from rebuild.stdio_fixture import receive, run, send, start

ROOT = Path(__file__).resolve().parents[2]
NONE: Record = {}
TASK_META: Record = {"io.modelcontextprotocol/clientCapabilities": {"extensions": {TASKS: NONE}}}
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
        mock = patch.object(self.server.web, "start", return_value="")
        mock.start()
        self.addCleanup(mock.stop)

    def create(self, parent: str = "parent_a", state: str = "done", title: str = "session"):
        registry = Registry(parent)
        directory = registry.create(Request("claude", "model", "high", str(self.home), str(self.brief), title=title, role="think"))
        registry.update(directory, **session_record(vendor_ref="vendor-1", launcher=None))
        if state in ("done", "failed", "stopped"):
            registry.finish(directory, session_record(state=state))
        else:
            registry.update(directory, **session_record(state=state))
        return registry, directory

    def spawn_fixture(self, request: Request) -> str:
        return self.registry.create(request).name

    def test_corrupt_record_is_listed_and_isolated(self):
        _, good = self.create()
        for bad, text in (("truncated", '{"state": "do'), ("wrongtype", "[]")):
            with self.subTest(bad=bad):
                directory = self.registry.path(bad)
                directory.mkdir()
                (directory / "state.json").write_text(text)
                listing = self.server.call("sessions", {"scope": "all"})
                self.assertFalse(listing["isError"])
                body = listing["content"][0]["text"]
                self.assertIn(good.name[:8], body)
                self.assertRegex(body, rf"corrupt: {bad}: \w+")
                one = self.server.call("sessions", {"session": good.name})
                self.assertFalse(one["isError"])
                for tool in ("sessions", "stop"):
                    broken = self.server.call(tool, {"session": bad})
                    self.assertTrue(broken["isError"])
                    self.assertIn(f"corrupt: {bad}", broken["content"][0]["text"])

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
        self.assertEqual(init["capabilities"], {"tools": {}})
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

    def test_july_discovery_and_per_request_opt_in(self):
        found = self.server.handle({"method": "server/discover"})
        self.assertEqual((found["ttlMs"], found["cacheScope"]), (0, "private"))
        for version in ("2026-07-28", "2025-11-25", None):
            meta = {"io.modelcontextprotocol/protocolVersion": version} if version else {}
            listed = self.server.handle({"method": "tools/list", "params": {"_meta": meta}})
            self.assertEqual("ttlMs" in listed, version == "2026-07-28")
            self.assertEqual("cacheScope" in listed, version == "2026-07-28")
        self.assertEqual(found["supportedVersions"], ["2026-07-28", "2025-11-25"])
        self.assertEqual(found["capabilities"]["extensions"], {"io.modelcontextprotocol/tasks": {}})
        params = {"name": "run", "arguments": {"role": "scout", "brief": "go"}}
        with (
            patch("delegate.worker.spawn", side_effect=self.spawn_fixture),
            patch("delegate.routing.select", return_value=(routing.CATALOG["luna"],)),
        ):
            task = self.server.handle({"method": "tools/call", "params": params | {"_meta": TASK_META}})
            plain = self.server.handle({"method": "tools/call", "params": params})
        self.assertEqual(task["resultType"], "task")
        self.assertEqual(task["status"], "working")
        self.assertEqual(len(task["taskId"]), 32)
        self.assertEqual(plain["resultType"], "complete")
        self.assertIn("Live view:", plain["content"][0]["text"])
        self.assertIn("Call sessions for status.", plain["content"][0]["text"])
        for removed in ("Notify:", "Watch:", "WARNING:", "Finished since"):
            self.assertNotIn(removed, plain["content"][0]["text"])
        self.assertFalse(list(self.registry.base.glob("*watch*")))
        with self.assertRaises(ValueError):
            self.server.handle({"method": "ping", "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "1900-01-01"}}})

    def test_task_methods_require_capability_on_every_request(self):
        _, directory = self.create(state="running")
        key = "io.modelcontextprotocol/clientCapabilities"
        for method in ("tasks/get", "tasks/cancel"):
            for meta in (NONE, {key: NONE}, {key: {"extensions": {"other": NONE}}}):
                denied = response(self.server, {"method": method, "params": {"taskId": directory.name, "_meta": meta}})
                needs = {"requiredCapabilities": {"extensions": {TASKS: NONE}}}
                self.assertEqual(denied, {"error": {"code": -32021, "message": "Missing required client capability", "data": needs}})
        self.assertEqual(self.registry.status(directory.name)["liveness"]["state"], "running")

    def test_task_terminal_results_survive_restart_and_owner_change(self):
        scoped, directory = self.create("parent_b", state="running")
        for state, status in (
            ("launching", "working"),
            ("unknown", "working"),
            ("done", "completed"),
            ("failed", "completed"),
            ("stopped", "cancelled"),
            ("interrupted", "completed"),
        ):
            if state in ("launching", "unknown"):
                scoped.update(directory, **session_record(state=state, reason="queued: provider busy"))
            else:
                scoped.finish(
                    directory,
                    session_record(
                        state=state,
                        summary={"text": "ANSWER " * 800},
                        outcome={"reason": "hung", "detail": "failure text"},
                        transcript={"path": "/x/t.jsonl"},
                    ),
                )
            task = Server().handle({"method": "tasks/get", "params": {"taskId": directory.name, "_meta": TASK_META}})
            self.assertEqual(task["status"], status)
            self.assertEqual(task["resultType"], "complete")
            self.assertIsNone(task["ttlMs"])
            if status == "completed":
                self.assertEqual(task["result"]["isError"], state != "done")
                self.assertNotIn("error", task)
                if state in ("failed", "interrupted"):
                    self.assertIn("failure text", task["result"]["content"][0]["text"])
                text = task["result"]["content"][0]["text"]
                for part in ("ANSWER ANSWER", "[cut at 4000 characters]", "full record: /x/t.jsonl"):
                    self.assertIn(part, text)
                self.assertEqual("full answer:" in text, state == "done")
            elif status == "cancelled":
                self.assertRegex(task["statusMessage"].split(" ┃ ")[0], r"^⏹ 🧠 session · cancelled · \d+s · model$")
                for part in ("ANSWER", "failure text", "/x/"):
                    self.assertNotIn(part, task["statusMessage"])
                self.assertIn("ANSWER ANSWER", task["result"]["content"][0]["text"])
            elif status == "working":
                self.assertRegex(task["statusMessage"].split(" ┃ ")[0], rf"^\S+ 🧠 session · {state} · \d+s · model$")
                self.assertNotIn("result", task)
        for ident in (directory.name[:8], "missing"):
            with self.assertRaises((ValueError, FileNotFoundError)):
                self.server.handle({"method": "tasks/get", "params": {"taskId": ident, "_meta": TASK_META}})

    def test_outstanding_restart_and_lost_terminal_response(self):
        for state in ("done", "failed", "stopped", "interrupted"):
            with self.subTest(state=state):
                scoped, directory = self.create(state="running")
                scoped.finish(directory, session_record(state=state, summary={"text": "durable answer"}))
                scoped.update(directory, **session_record(created_at=1))
                marker = (directory / "result.json").read_bytes()
                restarted = Server()
                with patch.object(restarted.web, "start", return_value=""):
                    listing = restarted.call("sessions", {})["content"][0]["text"]
                self.assertIn(directory.name[:8], listing)
                self.assertIn("outstanding", listing)
                self.assertFalse(scoped.status(directory.name)["liveness"]["delivered"])
                self.assertFalse(console.Data(scoped).row(scoped.status(directory.name))["delivered"])
                self.assertNotIn("result", restarted.task(directory.name, creating=True))
                self.assertFalse(scoped.status(directory.name)["liveness"]["delivered"])
                request: Record = {"method": "tasks/get", "params": {"taskId": directory.name, "_meta": TASK_META}}
                lost = restarted.handle(request)  # discard this response, then restart again
                self.assertTrue(scoped.status(directory.name)["liveness"]["delivered"])
                self.assertEqual(Server().handle(request), lost)
                self.assertIn("durable answer", json.dumps(lost))
                self.assertEqual((directory / "result.json").read_bytes(), marker)
                self.assertTrue(console.Data(scoped).row(scoped.status(directory.name))["delivered"])

    def test_legacy_result_without_delivery_key_is_already_delivered(self):
        scoped, directory = self.create(state="done")
        self.assertEqual(len(scoped.recent(0)[0]), 1)
        state = scoped.read(directory, "state.json")
        state["liveness"].pop("delivered")
        scoped.put(directory, "state.json", state)
        row = scoped.status(directory.name)
        self.assertTrue(row["liveness"]["delivered"])
        self.assertTrue(console.Data(scoped).row(row)["delivered"])
        self.assertEqual(scoped.recent(0), ([], 1))
        self.assertNotIn("delivered", scoped.read(directory, "state.json"))

    def test_only_terminal_single_session_read_acknowledges(self):
        scoped, directory = self.create(state="running")
        self.assertIs(scoped.read(directory, "state.json")["liveness"]["delivered"], False)
        self.server.call("sessions", {"session": directory.name})
        self.assertFalse(scoped.status(directory.name)["liveness"]["delivered"])
        scoped.finish(directory, session_record(state="done", summary={"text": "answer"}))
        self.server.cancel(directory.name)
        self.assertFalse(scoped.status(directory.name)["liveness"]["delivered"])
        first = self.server.call("sessions", {"session": directory.name})
        self.assertFalse(first["isError"])
        self.assertIn("answer", first["content"][0]["text"])
        self.assertTrue(scoped.status(directory.name)["liveness"]["delivered"])
        self.assertEqual(self.server.call("sessions", {"session": directory.name}), first)

    def test_task_cancel_uses_stop_and_resume_creates_a_new_task(self):
        _, directory = self.create(state="running")
        with patch("delegate.worker.stop", return_value={"survivors": [], "uncertain": False}) as stop:
            cancelled = self.server.handle({"method": "tasks/cancel", "params": {"taskId": directory.name, "_meta": TASK_META}})
            stop.assert_called_once_with(directory.name)
        self.assertEqual(cancelled, {"resultType": "complete"})
        self.registry.finish(directory, session_record(state="done", vendor_ref="vendor-1"))
        with patch("delegate.worker.spawn", side_effect=self.spawn_fixture):
            task = self.server.handle(
                {"method": "tools/call", "params": {"name": "resume", "arguments": {"session": directory.name}, "_meta": TASK_META}}
            )
        self.assertEqual(task["resultType"], "task")
        self.assertNotEqual(task["taskId"], directory.name)
        self.assertEqual(self.registry.request(self.registry.path(task["taskId"])).previous_session, directory.name)

    def test_late_cancel_does_not_assemble_answer_or_stop(self):
        _, directory = self.create(state="done")
        with patch.object(self.server, "task", side_effect=AssertionError("assembled answer")), patch("delegate.worker.stop") as stop:
            self.assertEqual(
                self.server.handle({"method": "tasks/cancel", "params": {"taskId": directory.name, "_meta": TASK_META}}),
                {"resultType": "complete"},
            )
            stop.assert_not_called()
        self.assertEqual(self.registry.status(directory.name)["liveness"]["state"], "done")

    def test_task_polls_reuse_activity_summary(self):
        _, directory = self.create(state="running")
        item = {"k": "command", "s": "finished", "at": 200, "t": "private command", "x": 0}
        (directory / "activity.jsonl").write_text(json.dumps(item) + "\n")
        console.activity_summary.cache_clear()
        with patch("delegate.console.complete_records", wraps=console.complete_records) as read:
            first = self.server.task(directory.name)
            self.assertEqual(self.server.task(directory.name)["statusMessage"], first["statusMessage"])
            read.assert_called_once()
            self.assertRegex(first["statusMessage"], r" · 💭 thinking · .* · 1 cmds · model$")

    def test_assignment_survives_resume_without_result(self):
        for role in ("scout", "think", "build"):
            with self.subTest(role=role):
                registry = Registry("parent_a")
                first = registry.create(Request("claude", "model", "high", str(self.home), str(self.brief), role=role))
                registry.update(first, **session_record(vendor_ref="vendor-1", launcher=None, state="interrupted"))
                ids, previous = [first.name], first
                for _ in range(2):
                    with patch("delegate.worker.spawn", side_effect=self.spawn_fixture):
                        arguments = {"session": previous.name}
                        task = self.server.handle(
                            {"method": "tools/call", "params": {"name": "resume", "arguments": arguments, "_meta": TASK_META}}
                        )
                    previous = registry.path(task["taskId"])
                    registry.update(previous, **session_record(state="interrupted", launcher=None))
                    ids.append(previous.name)
                    self.assertEqual(task["assignmentId"], first.name)
                self.assertEqual(len(set(ids)), 3)
                for name in ids:
                    self.assertEqual(registry.status(name)["identity"]["assignment"], first.name)
                    self.assertEqual(registry.status(name)["result"]["vendor_ref"], "vendor-1")
                    self.assertEqual(self.server.task(name)["assignmentId"], first.name)

    def test_owner_label_and_notice(self):
        row = session_record(owner="", host="Codex", cwd="/x/repo", parent_id="abcdef123")
        self.assertEqual(owner_label(row), "Codex · repo · abcdef")
        self.assertEqual(owner_label(session_record(row, owner="My session")), "My session")
        with patch("delegate.worker.invoke") as run, patch.dict("os.environ", {"DELEGATE_NOTIFY": "1"}), patch("sys.platform", "darwin"):
            worker.notify(session_record(row, state="done", session_id="s" * 32, title='a"b'))
        self.assertIn("done · Codex · repo · abcdef", run.call_args.args[1][2])

    def test_read_only_recovery_is_identical_in_describe_and_task(self):
        _, directory = self.create(state="failed")
        detail = "output redirection or command substitution"
        self.registry.finish(
            directory,
            session_record(
                state="failed",
                outcome={"reason": "read_only", "detail": detail},
                problems=["partial work possible"],
                summary={"text": "partial answer"},
            ),
        )
        recovery = (
            f"Read-only policy stopped this run: {detail}. Commands may already have executed. "
            "For an authorized file write, start a new run with role=build and inspect partial work first. "
            "For analysis, request final text. Plain resume keeps the same restriction."
        )
        for text in (self.server.task(directory.name)["result"]["content"][0]["text"], describe(self.registry.status(directory.name))):
            self.assertIn(recovery, text)
            self.assertIn("read_only", text)
            self.assertIn(detail, text)
            self.assertIn("problems: partial work possible", text)

    def test_full_answer_path_is_only_shown_for_long_done_answers(self):
        _, directory = self.create()
        for state, length in (("done", 4000), ("done", 4001), ("failed", 4001)):
            self.registry.finish(directory, session_record(state=state, summary={"text": "x" * length}))
            self.assertEqual("full answer: " in describe(self.registry.status(directory.name)), state == "done" and length > 4000)

    def test_models_scope_lists_the_catalog_and_descriptions_stay_small(self):
        with patch("delegate.harnesses.Adapter.ready", return_value=(False, "not logged in", Readiness(state="not_ready"))):
            result = self.server.call("sessions", {"scope": "models"})
        text = result["content"][0]["text"]
        self.assertIn("sol = codex/gpt-6.1-sol (mid/high; not logged in)", text)
        self.assertIn("Any other: harness:model-id", text)
        self.assertIn("high=[sol,opus,astra,fable]", text)
        for name, mode in routing.sandbox().items():
            self.assertIn(f"{name}: {mode}", text)
        self.assertEqual(
            VERBS["run"][2],
            (
                "scout=find facts; think=analyze/plan/review; both return text only. build=write any file, even reports. "
                "Set model only if user-named. Pass cwd and owner. Show Live view. "
                "Workers must not run git mutations."
            ),
        )
        tools = self.server.handle({"method": "tools/list"})["tools"]
        self.assertEqual(tools[0]["inputSchema"]["properties"]["role"]["enum"], ["scout", "build", "think"])
        self.assertIn("think=analyze/plan/review", VERBS["run"][2])

    def test_models_scope_uses_local_overrides_and_model_specific_readiness(self):
        config = self.home / "config" / "delegate" / "models.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"tiers": {"high": ["astra", "sol"]}, "sandbox": {"codex": "sandboxed"}}))

        def fake(h: object, m: str, e: dict[str, str]):
            return m == "gpt-6.3-astra", "" if m == "gpt-6.3-astra" else "no login", Readiness(state="ready", executable="/x")

        with patch("delegate.harnesses.Adapter.ready", autospec=True, side_effect=fake):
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
        self.assertTrue(scoped.read(b, "state.json")["liveness"]["stop_requested"])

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
            patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/x"))),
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
            patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))),
            patch("delegate.worker.spawn", side_effect=self.spawn_fixture),
        ):
            result = self.server.call("run", {"brief": "fixture", "role": "scout"})
            self.assertFalse(result["isError"], result)
            self.assertIn("Live view unavailable: port busy", result["content"][0]["text"])
            self.assertIn("Call sessions for status.", result["content"][0]["text"])
            session = result["_meta"]["delegate/files"][0]["session"]
            with patch("delegate.worker.stop", return_value={"survivors": [], "uncertain": False}) as stop:
                result = self.server.call("stop", {"session": session})
            stop.assert_called_once_with(session)
            self.assertFalse(result["isError"], result)
            self.assertIn("Live view unavailable: port busy", result["content"][0]["text"])

    def test_resume_supervisor_observation_gate(self):
        for kind, refused in (("matching", True), ("unknown", True), ("gone", False)):
            with self.subTest(kind=kind):
                registry, directory = self.create(state="done")
                registry.update(directory, **session_record(supervisor=NATIVE))
                with (
                    patch("delegate.worker.spawn", side_effect=self.spawn_fixture) as launch,
                    patch("delegate.server.observation", return_value=kind),
                ):
                    result = self.server.call("resume", {"session": directory.name})
                self.assertEqual(result["isError"], refused, result)
                if refused:
                    self.assertIn("supervisor still finalizing", result["content"][0]["text"])
                    launch.assert_not_called()
                else:
                    launch.assert_called_once()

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
        registry.update(directory, **session_record(supervisor=NATIVE, worker=survivor, dead_since=0))

        def observe(raw: ProcessIdentity | None) -> str:
            return "matching" if raw == survivor else "gone"

        with (
            patch("delegate.registry.observation", side_effect=observe),
            patch("delegate.server.observation", side_effect=observe),
            patch.object(self.server, "launch") as launch,
        ):
            self.assertEqual(registry.status(directory.name)["liveness"]["state"], "interrupted")
            result = self.server.call("resume", {"session": directory.name})
        self.assertTrue(result["isError"])
        self.assertIn("worker still active or identity unknown", result["content"][0]["text"])
        launch.assert_not_called()

    def test_resume_retains_reference_and_rejects_active_duplicate(self):
        scoped, directory = self.create("parent_b", "interrupted")
        saved = json.loads(scoped.file(directory, "request.json").read_text())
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
        self.assertEqual(self.registry.read(self.registry.path(new_id), "state.json")["result"]["vendor_ref"], "vendor-1")

    def test_resume_refuses_a_duplicate_created_after_the_snapshot(self):
        scoped, original = self.create(state="interrupted")
        rows = self.registry.list_all()
        _, active = self.create(state="running")
        scoped.update(original, **session_record(resumed_by=active.name))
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
            self.assertEqual(inputs.session, self.registry.read(directory, "state.json")["liveness"]["attempt_id"])
            self.assertIsInstance(inputs.access_policy, agent.ClaudeAccess)
            self.assertEqual(inputs.read_roots, (str(directory),))
            return seen[-1]

        with (
            patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/claude"))),
            patch("delegate.worker.identity", return_value=NATIVE),
            patch("delegate.harnesses.Adapter.make", return_value=real),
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
        self.registry.finish(directory, session_record(state="done", transcript={"path": str(transcript), "unavailable": None}))
        result = self.server.call("sessions", {})
        self.assertNotIn(str(transcript), result["content"][0]["text"])
        self.assertEqual(result["_meta"]["delegate/files"][0]["transcript"]["path"], str(transcript))

    def test_stdio_concurrency_and_eof_drain(self):
        _, directory = self.create()
        proc = start(self.home, self.addCleanup, trace=True)
        if not (proc.stdin and proc.stdout and proc.stderr):
            raise AssertionError("missing subprocess pipe")
        run(proc, "secret-first", "first")
        wait_for((self.home / "first.entered").exists)
        run(proc, 2, "second")
        wait_for((self.home / "second.entered").exists)
        before = time.monotonic()
        send(
            proc,
            3,
            "tasks/get",
            {
                "taskId": directory.name,
                "_meta": {
                    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                    "io.modelcontextprotocol/clientCapabilities": {"extensions": {"io.modelcontextprotocol/tasks": {}}},
                },
            },
        )
        reply = receive(proc)
        elapsed = (time.monotonic() - before) * 1000
        self.assertEqual((reply["id"], reply["result"]["status"]), (3, "completed"))
        print(f"stdio tasks/get during two blocked runs: {elapsed:.1f} ms", file=sys.stderr)
        self.assertFalse((self.home / "first.release").exists())
        send(proc, 4, "tasks/cancel", {"taskId": directory.name, "_meta": TASK_META})
        cancelled = receive(proc)
        self.assertEqual((cancelled["id"], cancelled["result"]), (4, {"resultType": "complete"}))
        proc.stdin.close()
        (self.home / "second.release").touch()
        self.assertEqual(receive(proc)["id"], 2)
        self.assertIsNone(proc.poll())
        (self.home / "first.release").touch()
        self.assertEqual(receive(proc)["id"], "secret-first")
        self.assertEqual(proc.wait(timeout=HANG_CAP), 0)
        self.assertEqual(proc.stdout.read(), "")
        lines = proc.stderr.read().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn("status=completed", " ".join(lines))
        for secret in (directory.name, "secret-first", str(self.home), "arguments", "brief"):
            self.assertNotIn(secret, " ".join(lines))
        self.assertIn("protocol=2026-07-28 tasks=True", " ".join(lines))
        for line in lines:
            self.assertRegex(line, r"id=[0-9a-f]{12} elapsedMs=[0-9.]+ protocol=(2025-11-25|2026-07-28) tasks=(True|False)")

    def test_stdio_worker_errors_and_bounded_shutdown(self):
        for drain in (False, True):
            proc = start(self.home, self.addCleanup, drain=drain)
            if not (proc.stdin and proc.stdout and proc.stderr):
                raise AssertionError("missing subprocess pipe")
            run(proc, 7, "explode")
            wait_for((self.home / "explode.entered").exists)
            proc.stdin.close()
            if not drain:
                (self.home / "explode.release").touch()
            reply = receive(proc)
            self.assertEqual((reply["id"], reply["error"]["code"]), (7, -32603))
            self.assertEqual(proc.wait(timeout=HANG_CAP), 0)
            self.assertEqual(proc.stdout.read(), "")
            self.assertEqual(proc.stderr.read(), "")
            (self.home / "explode.entered").unlink()
            (self.home / "explode.release").unlink(missing_ok=True)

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
     patch('delegate.harnesses.Adapter.ready',return_value=(True,'',Readiness(state="ready", executable='/x'))):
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
        stdin.write(
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tasks/get", "params": {"taskId": "f" * 32, "_meta": TASK_META}}) + "\n"
        )
        stdin.flush()
        self.assertEqual(json.loads(stdout.readline())["error"]["code"], -32602)
        stdin.close()
        self.assertEqual(proc.wait(timeout=HANG_CAP), 0, stderr.read())
        stdout.close()
        stderr.close()

    def cli(self, argv: list[str]) -> tuple[int, str, str]:
        output, error = io.StringIO(), io.StringIO()
        with patch("delegate.__main__.Server", return_value=self.server), redirect_stdout(output), redirect_stderr(error):
            code = main(argv)
        return code, output.getvalue(), error.getvalue()

    def test_cli_help_tree_and_shared_parameters(self):
        assert_help_tree(parser())
        for name, (_, properties, _) in VERBS.items():
            self.assertTrue(callable(getattr(self.server, name)))
            with self.subTest(name=name):
                output = io.StringIO()
                with redirect_stdout(output), self.assertRaises(SystemExit) as caught:
                    parser().parse_args([name, "--help"])
                self.assertEqual(caught.exception.code, 0)
                for key in properties:
                    self.assertIn(key if key != "scope" else "--models", output.getvalue())
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as invalid:
                    parser().parse_args([name, "--unknown-flag"])
                self.assertEqual(invalid.exception.code, 2)

    def test_cli_run_brief_file_and_resume_reuse_launch(self):
        self.server.web.url = "http://127.0.0.1:12345/"
        self.brief.write_text("café\nsecond line")
        request = Request("claude", "model", "low", str(self.home), str(self.brief), role="scout")
        with (
            patch("delegate.server.run_request", return_value=request) as routed,
            patch("delegate.worker.spawn", side_effect=self.spawn_fixture),
        ):
            code, output, error = self.cli(
                [
                    "run",
                    "--role",
                    "scout",
                    "--brief-file",
                    str(self.brief),
                    "--cwd",
                    str(self.home),
                    "--model",
                    "claude:model",
                    "--title",
                    "task",
                    "--owner",
                    "Denis",
                ]
            )
            self.assertEqual((code, error), (0, ""))
            selected = self.registry.list_all()[0]["identity"]["session_id"]
            self.assertIn(selected, output)
            self.assertIn(self.server.web.url + "#" + selected, output)
            self.assertEqual(Path(self.registry.request(self.registry.path(selected)).brief).read_text(), self.brief.read_text())
            self.assertEqual(routed.call_args.args[0]["owner"], "Denis")
            self.assertEqual(routed.call_args.args[0]["title"], "task")
            self.assertEqual(routed.call_args.args[0]["model"], "claude:model")
            self.registry.finish(self.registry.path(selected), session_record(state="done", vendor_ref="native", launcher=None))
            code, resumed, error = self.cli(["resume", selected[:8], "--brief", "continue"])
            self.assertEqual((code, error), (0, ""))
            new = self.registry.read(self.registry.path(selected), "state.json")["liveness"]["resumed_by"]
            self.assertIn(self.server.web.url + "#" + new, resumed)
            self.assertEqual(self.registry.request(self.registry.path(new)).resume, "native")

    def test_cli_inspection_models_and_failures(self):
        _, directory = self.create()
        code, output, error = self.cli(["sessions", directory.name[:8], "--json"])
        self.assertEqual((code, error), (0, ""))
        self.assertEqual(json.loads(output)["session_id"], directory.name)
        with patch("delegate.server.models_text", return_value="catalog"):
            self.assertIn("catalog", self.cli(["sessions", "--models"])[1])
        for argv in (
            ["run", "--role", "scout", "--brief-file", str(self.home / "absent")],
            ["run", "--role", "scout", "--brief", " "],
            ["resume", "missing", "--brief", "continue"],
        ):
            with self.subTest(argv=argv):
                code, output, error = self.cli(argv)
                self.assertEqual(code, 1)
                self.assertEqual(output, "")
                self.assertTrue(error)
        for argv in (
            ["run", "--role", "scout"],
            ["run", "--role", "scout", "--brief", "a", "--brief-file", "b"],
            ["sessions", "--all", "--models"],
        ):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as invalid:
                self.cli(argv)
            self.assertEqual(invalid.exception.code, 2)
