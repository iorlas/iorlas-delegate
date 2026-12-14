"""Watch liveness, owner isolation, Stop protocol and truthful MCP results."""

import importlib.util
import json
import os
import signal
import subprocess
import sys
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from typing import override
from unittest.mock import patch

import hermetic  # noqa: F401
from process_lock import ProcessLock

from delegate import __main__ as cli
from delegate.process import invoke
from delegate.registry import Registry, Request
from delegate.server import Server
from delegate.watch import watch
from delegate.watch_state import armed, block_reason, command, warning

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("stop_hook", ROOT / "hooks/stop.py")
if not SPEC or not SPEC.loader:
    raise RuntimeError("hook module unavailable")
HOOK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HOOK)


class WatchGuard(unittest.TestCase):
    @override
    def setUp(self):
        self.home = Path(os.environ["HOME"])
        self.owner = str(uuid.uuid4())
        env = patch.dict(os.environ, {"DELEGATE_DATA_DIR": str(self.home / "data"), "CLAUDE_CODE_SESSION_ID": self.owner})
        env.start()
        self.addCleanup(env.stop)
        observe = patch("delegate.registry.observation", return_value="matching")
        observe.start()
        self.addCleanup(observe.stop)
        self.registry = Registry()
        self.brief = self.home / "brief.txt"
        self.brief.write_text("fixture")

    def create(self, owner: str | None = None, state: str = "running"):
        registry = Registry(owner or self.owner)
        directory = registry.create(Request("claude", "fake", "low", str(self.home), str(self.brief), title="cheap scout"))
        registry.update(directory, state=state)
        return directory

    def check(self, *args: str):
        output = StringIO()
        with redirect_stdout(output):
            code = cli.main(["watch-check", *args])
        return code, output.getvalue()

    def hook(self, raw: str, result: subprocess.CompletedProcess[str] | None = None):
        output, errors = StringIO(), StringIO()
        with (
            patch("sys.stdin", StringIO(raw)),
            redirect_stdout(output),
            redirect_stderr(errors),
            patch.object(HOOK.subprocess, "run", return_value=result) as run,
        ):
            HOOK.main()
        return output.getvalue(), errors.getvalue(), run

    def test_empty_active_unarmed_and_owner_scope(self):
        self.assertEqual(self.check(), (0, ""))
        self.create(str(uuid.uuid4()))
        self.assertEqual(self.check(), (0, ""))
        directory = self.create()
        code, text = self.check()
        self.assertEqual(code, 2)
        self.assertIn(directory.name[:8] + " cheap scout", text)
        self.assertIn(command(self.registry), text)
        self.assertIn("nothing will wake you", text)
        code, text = self.check("--json", "--owner", self.owner)
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(text)["decision"], "block")
        with patch.object(Registry, "list_all", side_effect=AssertionError("global scan")):
            self.assertEqual(self.check("--owner", str(uuid.uuid4())), (0, ""))
        self.registry.finish(directory, {"state": "done"})
        self.assertEqual(self.check(), (0, ""))

    def test_armed_is_lock_not_metadata_and_kill_releases(self):
        self.create()
        self.assertIsNone(armed(self.registry))
        metadata = self.registry.base / "watch.armed.json"
        metadata.write_text(json.dumps({"mode": "follow"}))
        self.assertIsNone(armed(self.registry))
        path = self.registry.base / "watch.armed.lock"
        with ProcessLock.acquire_exclusive(path):
            self.assertEqual(getattr(armed(self.registry), "mode", None), "follow")
            self.assertEqual(self.check(), (0, ""))
            self.assertEqual(warning(self.registry, self.registry.list()), "Watch: armed (follow)")
            metadata.write_text("broken")
            self.assertEqual(getattr(armed(self.registry), "mode", None), "unknown")
        script = "from pathlib import Path; from process_lock import ProcessLock; import time; "
        script += "lock=ProcessLock.acquire_exclusive(Path(__import__('sys').argv[1])); print('ready',flush=True); time.sleep(30)"
        holder = invoke(subprocess.Popen, [sys.executable, "-c", script, str(path)], stdout=subprocess.PIPE, text=True)
        if holder.stdout is None:
            self.fail("missing holder stdout")
        try:
            self.assertEqual(holder.stdout.readline(), "ready\n")
            self.assertIsNotNone(armed(self.registry))
            holder.send_signal(signal.SIGKILL)
            holder.wait(timeout=5)
            self.assertIsNone(armed(self.registry))
            self.assertTrue(block_reason(self.registry))
        finally:
            if holder.poll() is None:
                holder.kill()
                holder.wait(timeout=5)
            holder.stdout.close()

    def test_actual_watch_lifetime_and_poll_metadata(self):
        self.create()
        modes = []

        def sleep(_seconds):
            state = armed(self.registry)
            if state is None:
                self.fail("watch is unarmed while polling")
            modes.append(state.mode)
            self.assertEqual(state.pid, os.getpid())
            self.assertIsNotNone(state.polled_at)
            self.assertEqual(self.check(), (0, ""))

        for follow in (False, True):
            ticks = iter([0, 0, 0, 0, 2])
            with redirect_stdout(StringIO()):
                watch(timeout=1, follow=follow, monotonic=lambda ticks=ticks: next(ticks), sleep=sleep)
            self.assertIsNone(armed(self.registry))
        self.assertIn("oneshot", modes)
        self.assertIn("follow", modes)

    def test_hook_block_repeat_and_fail_open(self):
        self.create()
        reason = block_reason(self.registry)
        response = subprocess.CompletedProcess([], 2, json.dumps({"decision": "block", "reason": reason}), "")
        raw = {"session_id": self.owner, "stop_hook_active": False, "transcript_path": "/never/read"}
        output, errors, run = self.hook(json.dumps(raw), response)
        self.assertEqual(json.loads(output)["reason"], reason)
        self.assertEqual(errors, "")
        self.assertEqual(run.call_args.args[0][-2:], [self.owner, "--json"])
        self.assertLess(run.call_args.kwargs["timeout"], 1)
        output, errors, _ = self.hook(json.dumps(raw | {"stop_hook_active": True}), response)
        self.assertEqual(output, "")
        self.assertEqual(len(errors.splitlines()), 1)
        self.assertIn("WARNING:", errors)
        for bad in ("{", "null", "[]", "{}", '{"session_id":"../escape"}', '{"session_id":123}'):
            output, errors, run = self.hook(bad, response)
            self.assertEqual((output, errors), ("", ""))
            run.assert_not_called()
        for response in (subprocess.CompletedProcess([], 0, "", ""), subprocess.CompletedProcess([], 2, "broken", "")):
            self.assertEqual(self.hook(json.dumps(raw), response)[:2], ("", ""))
        with patch.object(HOOK.subprocess, "run", side_effect=OSError("broken")), patch("sys.stdin", StringIO(json.dumps(raw))):
            HOOK.main()

    def test_plugin_schema_and_result_warnings(self):
        hooks = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]
        self.assertEqual(set(hooks), {"Stop"})
        handler = hooks["Stop"][0]["hooks"][0]
        self.assertEqual(handler["type"], "command")
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/stop.py", handler["command"])
        self.assertEqual(handler["timeout"], 1)
        directory = self.create()
        server = Server()
        with patch.object(server.web, "start"), patch.object(Server, "perform", return_value=(directory.name, "Started")):
            for tool in ("run", "resume", "sessions"):
                args = {"brief": "fixture", "role": "scout"} if tool == "run" else {"session": directory.name}
                result = server.call(tool, args)
                self.assertFalse(result["isError"])
                self.assertIn("WARNING: no watch armed, 1 active: " + command(self.registry), result["content"][0]["text"])
            with ProcessLock.acquire_exclusive(self.registry.base / "watch.armed.lock"):
                (self.registry.base / "watch.armed.json").write_text('{"mode":"follow"}')
                self.assertIn("Watch: armed (follow)", server.call("sessions", {})["content"][0]["text"])
