"""Real worker inactivity stops and unchanged diagnostic surfaces, without vendor logins."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from typing import override
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401

from delegate import __main__ as cli
from delegate import console, harnesses, worker
from delegate.process import invoke
from delegate.registry import Record, Registry, Request
from delegate.server import Server, describe

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests/fakes/fake_agent.py"


class Idle(unittest.TestCase):
    @override
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = patch.dict(os.environ, DELEGATE_DATA_DIR=str(self.home / "data"), DELEGATE_NOTIFY="0", PATH="", PYTHONPATH=str(ROOT / "src"))
        env.start()
        self.addCleanup(env.stop)
        self.exe = self.home / "claude"
        self.brief = self.home / "brief"
        self.brief.write_text("Do the task.")

    def fake(self, scenario: str):
        self.exe.write_text(
            f"#!{sys.executable}\nimport runpy,sys\nsys.argv = [{str(FAKE)!r}, {scenario!r}]\n"
            f"runpy.run_path({str(FAKE)!r}, run_name='__main__')\n"
        )
        self.exe.chmod(0o700)

    def test_defaults_come_from_any_agent(self):
        for name in harnesses.NAMES:
            harness = harnesses.make(name, {}, self.home / name)
            self.assertIs(harness.limits, agent.Limits.for_harness(harness.kind))

    def test_worker_silence_and_healthy_gap(self):
        for scenario, limit, state in (("stall", 0.5, "failed"), ("gap", 3, "done")):
            with self.subTest(scenario=scenario):
                self.fake(scenario)
                registry = Registry()
                registry.since()
                directory = registry.create(Request("claude", "fake", "high", str(self.home), str(self.brief), str(self.exe), timeout=8))
                with patch.object(agent.ClaudeHarness, "limits", agent.Limits(first_event_s=5, silence_s=limit)):
                    worker.execute(directory)
                result = registry.read(directory, "result.json")
                self.assertEqual(result["state"], state)
                if scenario == "gap":
                    self.assertEqual(result["summary"]["text"], "fake answer")
                    self.assertIsNone(result["outcome"])
                    self.assertEqual(result["stops"], [])
                    continue
                outcome = result["outcome"]
                if outcome is None:
                    self.fail("missing hung outcome")
                self.assertEqual(outcome["reason"], "hung")
                message = "hung: " + outcome["detail"]
                self.assertRegex(message, r"^hung: no activity for [\d.]+ s \(limit 0.5 s\)$")
                self.assertEqual(result["attempts"][0]["outcome"], outcome)
                self.assertEqual(registry.read(directory, "attempt-" + result["attempt_id"] + ".json")["outcome"], outcome)
                server = Server()
                with patch.object(server.web, "start", return_value=""):
                    text = server.call("sessions", {})["content"][0]["text"]
                self.assertIn(" · hung", text)
                self.assertIn(message, describe(registry.status(directory.name)))
                output = StringIO()
                with redirect_stdout(output):
                    self.assertEqual(cli.wait(directory.name, 1), 1)
                self.assertIn(message, output.getvalue())
                self.assertIn(message, console.Data(registry).row(registry.status(directory.name))["problems"])

    def test_real_stdio_hung_session(self):
        self.fake("stall")
        # Inject only the test deadline into the detached supervisor; native spawn/registration/stopping remain real.
        child = """import sys
from pathlib import Path
from unittest.mock import patch
import any_agent as agent
from delegate.worker import execute
with patch.object(agent.ClaudeHarness, 'limits', agent.Limits(first_event_s=5, silence_s=0.5)):
 execute(Path(sys.argv[1]))
"""
        bootstrap = f"""import sys,time
from dataclasses import replace
from unittest.mock import patch
from any_agent.readiness import Readiness
from delegate import worker
from delegate.registry import Registry
from delegate.server import main
real_spawn, real_invoke = worker.spawn, worker.invoke
def supervisor(fn, argv, **kw):
 return real_invoke(fn, [sys.executable, '-c', {child!r}, argv[-1]], **kw)
def launch(request):
 with patch('delegate.worker.invoke', side_effect=supervisor):
  session = real_spawn(replace(request, exe={str(self.exe)!r}, timeout=8))
 directory = Registry().path(session)
 deadline = time.monotonic() + 12
 while not (directory / 'result.json').exists() and time.monotonic() < deadline:
  time.sleep(0.05)
 return session
with patch('delegate.worker.spawn', side_effect=launch), patch('delegate.web.Manage.start', return_value=''), \\
     patch('delegate.harnesses.ready', return_value=(True, '', Readiness(state='ready', executable={str(self.exe)!r}))):
 main()
"""
        frames: list[Record] = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "run", "arguments": {"brief": "do work", "role": "scout", "model": "claude:fake"}},
            },
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "sessions", "arguments": {}}},
        ]
        proc = invoke(
            subprocess.run,
            [sys.executable, "-B", "-c", bootstrap],
            input="".join(json.dumps(frame) + "\n" for frame in frames),
            text=True,
            capture_output=True,
            timeout=20,
            env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        launched = replies[1]["result"]
        self.assertFalse(launched["isError"], launched)
        session = launched["_meta"]["delegate/files"][0]["session"]
        result = Registry().read(Registry().path(session), "result.json")
        self.assertEqual(result["state"], "failed")
        self.assertIn("hung: no activity for ", launched["content"][0]["text"])
        self.assertIn("hung", replies[2]["result"]["content"][0]["text"])
        outcome = result["outcome"]
        if outcome is None:
            self.fail("missing hung outcome")
        print("MCP real check:", session, result["state"], "hung:", outcome["detail"])
