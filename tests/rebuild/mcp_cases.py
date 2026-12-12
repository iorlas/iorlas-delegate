"""Socket-free, hermetic MCP tests. Native custody is covered separately."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
from stream_proc import ProcessObservation

from delegate import __main__ as cli
from delegate import console, routing, worker
from delegate.registry import Registry, Request, owner_label
from delegate.server import DESCRIPTIONS, Server, describe

ROOT = Path(__file__).resolve().parents[2]
NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}


class MCP(unittest.TestCase):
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

    def create(self, parent="parent_a", state="done", title="session"):
        registry = Registry(parent)
        directory = registry.create(Request("claude", "model", "high", str(self.home), str(self.brief), title=title, role="think"))
        registry.update(directory, vendor_ref="vendor-1", launcher=None)
        if state in ("done", "failed", "stopped"):
            registry.finish(directory, {"state": state})
        else:
            registry.update(directory, state=state)
        return registry, directory

    def test_listing_and_result_shape(self):
        init = self.server.handle({"method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
        self.assertEqual(init["capabilities"], {"tools": {"listChanged": True}})
        tools = self.server.handle({"method": "tools/list"})["tools"]
        self.assertEqual({t["name"] for t in tools}, {"run", "sessions", "stop", "resume"})
        self.create()
        result = self.server.call("sessions", {})
        self.assertNotIn("structuredContent", result)
        self.assertEqual(len(result["content"]), 1)
        self.assertIn("Live view: ", result["content"][0]["text"])
        self.assertLess(len(json.dumps(result).encode()), 100000)

    def test_owner_label_and_notice(self):
        row = {"owner": "", "host": "Codex", "cwd": "/x/repo", "parent_id": "abcdef123"}
        self.assertEqual(owner_label(row), "Codex · repo · abcdef")
        self.assertEqual(owner_label(row | {"owner": "My session"}), "My session")
        env = patch.dict("os.environ", {"DELEGATE_NOTIFY": "1"})
        with patch("delegate.worker.subprocess.run") as run, env, patch("sys.platform", "darwin"):
            worker.notify(row | {"state": "done", "session_id": "s" * 32, "title": 'a"b'})
        self.assertIn("done · Codex · repo · abcdef", run.call_args.args[0][2])

    def test_wait_prints_the_closing_answer_and_run_hands_out_the_command(self):
        _, directory = self.create(state="running")
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.wait(directory.name, 0.2), 2)  # still running after the timeout
        self.assertIn("still running", out.getvalue())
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
        spawn = patch("delegate.worker.spawn", side_effect=lambda request: self.registry.create(request).name)
        with patch("delegate.routing.select", return_value=(routing.CATALOG["luna"],)), spawn:
            result = self.server.call("run", {"role": "scout", "brief": "go"})
        self.assertFalse(result["isError"], result)
        notify = result["content"][0]["text"].split("Notify: ")[1]
        command = shlex.split(notify)
        self.assertEqual(command, [sys.executable, "-B", str(ROOT / "src/delegate/server.py"), "wait", command[-1]])
        self.assertTrue((self.registry.path(command[-1]) / "request.json").is_file())

    def test_read_only_recovery_is_identical_in_describe_and_notify(self):
        _, directory = self.create(state="failed")
        detail = "output redirection or command substitution"
        self.registry.finish(directory, {
            "state": "failed", "outcome": {"reason": "read_only", "detail": detail},
            "problems": ["partial work possible"], "summary": {"text": "partial answer"},
        })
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
            patch.object(self.server, "perform", return_value=(directory.name, "Started")),
        ):
            result = self.server.call("run", {"role": "scout", "brief": "go"})
        notify = result["content"][0]["text"].split("Notify: ")[1]
        self.assertEqual(shlex.split(notify), [interpreter, "-B", str(script.resolve()), "wait", directory.name])

    def test_wait_uses_registry_grace_for_a_late_result(self):
        _, directory = self.create(state="running")
        done = {"state": "done", "transcript": {"path": "/x/t.jsonl", "unavailable": None}, "summary": {"text": "LATE ANSWER"}}

        def land(_seconds):  # the worker's own result arrives while wait is still in doubt
            self.registry.finish(directory, done)

        out = StringIO()
        with (patch("delegate.registry.observation", return_value="gone"),
              patch("delegate.__main__.time.sleep", side_effect=land), redirect_stdout(out)):
            self.assertEqual(cli.wait(directory.name, 0), 0)
        self.assertIn("LATE ANSWER", out.getvalue())

    def test_models_scope_lists_the_catalog_and_descriptions_carry_the_notify_rule(self):
        with patch("delegate.harnesses.ready", return_value=(False, "not logged in", "")):
            result = self.server.call("sessions", {"scope": "models"})
        text = result["content"][0]["text"]
        self.assertIn("sol = codex/gpt-6.1-sol (mid/high; not logged in)", text)
        self.assertIn("Any other: harness:model-id", text)
        self.assertIn("high=[sol,opus,astra,fable]", text)
        for name, mode in routing.SANDBOX.items():
            self.assertIn(f"{name}: {mode}", text)
        self.assertIn("Notify", DESCRIPTIONS["run"])
        self.assertEqual(DESCRIPTIONS["run"], (
            "scout=find facts; think=analyze/plan/review; both return text only. build=write any file, even reports. "
            "Set model only if user-named. Pass cwd and owner. Show Live view; run Notify in background for completion. "
            "Workers must not run git mutations."
        ))
        tools = self.server.handle({"method": "tools/list"})["tools"]
        self.assertEqual(tools[0]["inputSchema"]["properties"]["role"]["enum"], ["scout", "build", "think"])
        self.assertIn("think=analyze/plan/review", DESCRIPTIONS["run"])

    def test_models_scope_uses_local_overrides_and_model_specific_readiness(self):
        config = self.home / "config" / "delegate" / "models.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"tiers": {"high": ["astra", "sol"]}, "sandbox": {"codex": "sandboxed"}}))
        with patch("delegate.harnesses.ready", side_effect=lambda h, m, e: (m == "gpt-6-astra", "no login", "/x")):
            result = self.server.call("sessions", {"scope": "models"})
        text = result["content"][0]["text"]
        self.assertIn("high=[astra,sol]", text)
        self.assertIn("codex: sandboxed", text)
        self.assertIn("astra = codex/gpt-6-astra (high; ready)", text)
        self.assertIn("sol = codex/gpt-6.1-sol (mid/high; no login)", text)
        self.assertIn("opus = claude/claude-opus-5-5 (unavailable; no login)", text)

    def test_scoping_and_cross_parent_stop(self):
        _, a = self.create()
        _, b = self.create("parent_b")
        for scope, expected in [("this", {a.name}), ("all", {a.name, b.name})]:
            result = self.server.call("sessions", {"scope": scope})
            self.assertEqual({f["session"] for f in result["_meta"]["delegate/files"]}, expected)
            text = result["content"][0]["text"]
            self.assertIn(a.name, text)
            self.assertEqual(b.name in text, scope == "all")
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

        def spawn(request):
            captured.append((request, Path(request.brief).read_text()))
            return worker_stub(request)

        def worker_stub(request):
            directory = self.registry.create(request)
            return directory.name

        args = {"brief": self.brief.read_text(), "role": "scout", "model": "codex:explicit", "title": "my title"}
        with patch("delegate.worker.spawn", side_effect=spawn), patch("delegate.harnesses.ready", return_value=(True, "", "/x")):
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
            patch("delegate.harnesses.ready", return_value=(True, "", "/fake")),
            patch("delegate.worker.spawn", side_effect=lambda request: self.registry.create(request).name),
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

    def test_resume_retains_reference_and_rejects_active_duplicate(self):
        scoped, directory = self.create("parent_b", "interrupted")
        saved = scoped.read(directory, "request.json")
        scoped.put(directory, "request.json", saved | {"fallback": [["codex", "other-model"]]})
        with (
            patch.object(self.server, "launch", return_value="new-session") as launch,
            patch("delegate.routing.select", side_effect=AssertionError("resume must not reroute")),
        ):
            result = self.server.call("resume", {"session": directory.name, "brief": "continue here"})
        self.assertFalse(result["isError"])
        request, text = launch.call_args.args
        self.assertEqual((request.resume, text), ("vendor-1", "continue here"))
        self.assertEqual((request.harness, request.model, request.effort), ("claude", "model", "high"))
        self.assertEqual((request.role, request.fallback), ("think", ()))
        _, active = self.create(state="running")
        with patch.object(self.server, "launch") as launch:
            self.assertTrue(self.server.call("resume", {"session": active.name})["isError"])
            launch.assert_not_called()

    def test_resume_admission_serializes_duplicate_requests(self):
        _, original = self.create(state="interrupted")

        def launch(request, text):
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

    def test_resume_is_forwarded_to_real_harness_launch_spec(self):
        request = Request("claude", "model", "high", str(self.home), str(self.brief), resume="saved-vendor")
        directory = self.registry.create(request)
        real = agent.ClaudeHarness(env=dict(os.environ))
        original = real.launch_spec
        seen = []

        def spec(inputs):
            seen.append(original(inputs))
            self.assertEqual(inputs.resume, "saved-vendor")
            return seen[-1]

        with (
            patch("delegate.harnesses.ready", return_value=(True, "", "/fake/claude")),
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

        def spawn(request):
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
        self.assertIn(str(transcript), result["content"][0]["text"])
        self.assertEqual(result["_meta"]["delegate/files"][0]["transcript"]["path"], str(transcript))

    def test_scripted_stdio_without_listener_or_native_identity(self):
        # Explicit fixtures for this transport test; process custody uses no such patches.
        bootstrap = f"""import sys
from unittest.mock import patch
from delegate.server import main
from delegate.registry import Registry
from delegate import worker
real=worker.spawn
def fake(request):
 return Registry().create(request).name
with patch('delegate.registry.identity',return_value={NATIVE!r}), patch('delegate.registry.observation',return_value='matching'), \\
     patch('delegate.web.Manage.start',return_value=''), patch('delegate.worker.spawn',side_effect=fake), \\
     patch('delegate.harnesses.ready',return_value=(True,'','/x')):
 main()
"""
        proc = subprocess.Popen(
            [sys.executable, "-B", "-c", bootstrap], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        stdin, stdout, stderr = proc.stdin, proc.stdout, proc.stderr
        assert stdin and stdout and stderr

        def call(method, params=None):
            stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n")
            stdin.flush()
            return json.loads(stdout.readline())["result"]

        self.assertIn("serverInfo", call("initialize"))
        self.assertEqual(len(call("tools/list")["tools"]), 4)
        result = call("tools/call", {"name": "run", "arguments": {"brief": "do work", "role": "scout", "model": "claude:fake"}})
        session = result["_meta"]["delegate/files"][0]["session"]
        for scope in ("all", "this"):
            self.assertIn(session, call("tools/call", {"name": "sessions", "arguments": {"scope": scope}})["content"][0]["text"])
        self.assertFalse(call("tools/call", {"name": "stop", "arguments": {"session": session}})["isError"])
        stdin.close()
        self.assertEqual(proc.wait(timeout=5), 0, stderr.read())
        stdout.close()
        stderr.close()
