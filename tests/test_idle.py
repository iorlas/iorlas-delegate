"""Real worker inactivity stops and unchanged diagnostic surfaces, without vendor logins."""

import json
import os
import signal
import subprocess
import sys
import time
import unittest
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import override
from unittest.mock import patch

import any_agent as agent
from any_agent.watch import Watchdog
from hermetic import HANG_CAP, wait_for
from rebuild.network_cases import install_fake_claude
from rebuild.stdio_fixture import run, start

from delegate import console, harnesses, worker
from delegate.process import invoke
from delegate.registry import Record, Registry, Request
from delegate.server import Server, describe

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def inactivity(limit: float, age: float, release: Path | None = None):
    poll = Watchdog.poll

    def aged(dog: Watchdog):
        if dog.events:
            dog.last = -age
            if release:
                release.touch()
        return poll(dog)

    with (
        patch.object(agent.ClaudeHarness, "limits", agent.Limits(first_event_s=5, silence_s=limit)),
        patch.object(agent, "run", partial(agent.run, clock=lambda: 0)),
        patch.object(Watchdog, "poll", aged),
    ):
        yield


class Idle(unittest.TestCase):
    @override
    def setUp(self):
        self.home = Path.home()
        env = patch.dict(os.environ, DELEGATE_DATA_DIR=str(self.home / "data"), DELEGATE_NOTIFY="0", PATH="", PYTHONPATH=str(ROOT / "src"))
        env.start()
        self.addCleanup(env.stop)
        self.brief = self.home / "brief"
        self.brief.write_text("Do the task.")

    def test_defaults_come_from_any_agent(self):
        for name in harnesses.ADAPTERS:
            harness = harnesses.ADAPTERS[name].make({}, self.home / name)
            self.assertIs(harness.limits, agent.Limits.for_harness(harness.kind))

    def test_worker_silence_and_healthy_gap(self):
        for scenario, limit, state in (("stall", 0.5, "failed"), ("gap", 3, "done")):
            with self.subTest(scenario=scenario):
                self.exe = install_fake_claude(self.home, scenario)
                registry = Registry()
                directory = registry.create(Request("claude", "fake", "high", str(self.home), str(self.brief), str(self.exe)))
                with inactivity(limit, 1.5 if scenario == "gap" else 0.5, self.home / "go"):
                    worker.execute(directory)
                result = registry.read(directory, "result.json")
                self.assertEqual(result["liveness"]["state"], state)
                if scenario == "gap":
                    self.assertEqual(result["result"]["summary"]["text"], "fake answer")
                    self.assertIsNone(result["result"]["outcome"])
                    self.assertEqual(result["result"]["stops"], [])
                    continue
                outcome = result["result"]["outcome"]
                if outcome is None:
                    self.fail("missing hung outcome")
                self.assertEqual(outcome["reason"], "hung")
                message = "hung: " + outcome["detail"]
                self.assertRegex(message, r"^hung: no activity for [\d.]+ s \(limit 0.5 s\)$")
                self.assertEqual(result["result"]["attempts"][0]["result"]["outcome"], outcome)
                attempt_file = "attempt-" + result["liveness"]["attempt_id"] + ".json"
                self.assertEqual(registry.read(directory, attempt_file)["result"]["outcome"], outcome)
                server = Server()
                with patch.object(server.web, "start", return_value=""):
                    text = server.call("sessions", {})["content"][0]["text"]
                self.assertIn(" · hung", text)
                self.assertIn(message, describe(registry.status(directory.name)))
                self.assertIn(message, Server().task(directory.name)["result"]["content"][0]["text"])
                self.assertIn(message, console.Data(registry).row(registry.status(directory.name))["problems"])

    def test_sigterm_exits_while_run_is_blocked(self):
        proc = start(self.home, self.addCleanup)
        run(proc, 1, "blocked")
        wait_for((self.home / "blocked.entered").exists)
        before = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        with patch("hermetic.HANG_CAP", 5):
            wait_for(lambda: proc.poll() is not None)
        elapsed = time.monotonic() - before
        self.assertEqual(proc.returncode, 0)
        self.assertFalse((self.home / "blocked.release").exists())
        print(f"stdio SIGTERM during blocked run: {elapsed:.3f} s", file=sys.stderr)

    def test_real_stdio_hung_session(self):
        self.exe = install_fake_claude(self.home)
        # Inject only the test deadline into the detached supervisor; native spawn/registration/stopping remain real.
        child = f"""import sys
sys.path.insert(0, {str(ROOT / "tests")!r})
from pathlib import Path
from test_idle import inactivity
from delegate.worker import execute
with inactivity(0.5, 0.5):
 execute(Path(sys.argv[1]))
"""
        bootstrap = f"""import sys
from hermetic import HANG_CAP, wait_for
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
  session = real_spawn(replace(request, exe={str(self.exe)!r}, timeout=HANG_CAP))
 directory = Registry().path(session)
 wait_for(lambda: (directory / 'result.json').exists())
 return session
with patch('delegate.worker.spawn', side_effect=launch), patch('delegate.web.Manage.start', return_value=''), \\
     patch('delegate.harnesses.Adapter.ready', return_value=(True, '', Readiness(state='ready', executable={str(self.exe)!r}))):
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
        ]
        proc = invoke(
            subprocess.run,
            [sys.executable, "-B", "-c", bootstrap],
            input="".join(json.dumps(frame) + "\n" for frame in frames),
            text=True,
            capture_output=True,
            timeout=HANG_CAP,
            env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT / "tests")))),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = {reply["id"]: reply for line in proc.stdout.splitlines() if (reply := json.loads(line))}
        launched = replies[2]["result"]
        self.assertFalse(launched["isError"], launched)
        session = launched["_meta"]["delegate/files"][0]["session"]
        result = Registry().read(Registry().path(session), "result.json")
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertIn("hung: no activity for ", launched["content"][0]["text"])
        # A dependent status query starts only after run has answered; responses may arrive out of order.
        status = invoke(
            subprocess.run,
            [sys.executable, "-B", "-c", bootstrap],
            input=json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "sessions"}}) + "\n",
            text=True,
            capture_output=True,
            timeout=HANG_CAP,
            env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT / "tests")))),
        )
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("hung", json.loads(status.stdout)["result"]["content"][0]["text"])
        outcome = result["result"]["outcome"]
        if outcome is None:
            self.fail("missing hung outcome")
        print("MCP real check:", session, result["liveness"]["state"], "hung:", outcome["detail"])
