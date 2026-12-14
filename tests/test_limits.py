"""Provider slots across native supervisors; fake agents never call a model."""

import fcntl
import io
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from contextlib import closing, redirect_stdout
from dataclasses import replace
from pathlib import Path
from typing import override
from unittest.mock import patch

import hermetic  # noqa: F401
from app_dirs import config_dir
from rebuild.network_cases import wait_for

from delegate import console, limits, routing, worker
from delegate.__main__ import wait
from delegate.process import invoke
from delegate.registry import Registry, Request
from delegate.server import describe, sessions_text

type Run = tuple[Registry, Path, subprocess.Popen[str]]

# Each worker has its own control files and writes start/end times outside its project.
FAKE = """import json, os, signal, sys, time
from pathlib import Path
if sys.argv[1:] == ["--version"]:
    print("2.1.0")
    sys.exit()
if sys.argv[1:] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True}))
    sys.exit()
sys.stdin.read()
control = Path(__file__).parent.parent / "control"
name = Path.cwd().name
(control / (name + ".start")).write_text(str(time.monotonic()))
(control / (name + ".model")).write_text(sys.argv[sys.argv.index("--model") + 1])
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ready"}]}}), flush=True)
while not (control / (name + ".release")).exists():
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "waiting"}]}}), flush=True)
    time.sleep(.1)
if name == "kill":
    os.kill(os.getppid(), signal.SIGKILL)
    time.sleep(.8)  # A surviving child must not inherit the provider lock.
(control / (name + ".end")).write_text(str(time.monotonic()))
print(json.dumps({"type": "result", "result": "fake answer", "session_id": name, "is_error": False}), flush=True)
"""


class ProviderLimits(unittest.TestCase):
    @override
    def setUp(self):
        self.home = Path.home()
        env = patch.dict(os.environ, DELEGATE_DATA_DIR=str(self.home / "data"), CLAUDE_CODE_SESSION_ID="owner")
        env.start()
        self.addCleanup(env.stop)
        self.control = self.home / "control"
        self.control.mkdir()
        self.binary = self.home / "bin" / "claude"
        self.binary.parent.mkdir()
        self.binary.write_text(f"#!{sys.executable}\n" + FAKE)
        self.binary.chmod(0o700)
        self.brief = self.home / "brief"
        self.brief.write_text("fake task")
        self.models({"local": {"parallel": 1, "models": ["sonnet", "haiku"]}})

    def models(self, providers: object):
        path = config_dir("delegate") / "models.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"providers": providers}))

    def start(self, name: str, model: str = "sonnet", timeout: float = 0, fallback: tuple[tuple[str, str], ...] = (), requested: str = ""):
        cwd = self.home / name
        cwd.mkdir()
        registry = Registry(name)  # Every run belongs to a distinct calling session.
        request = Request(
            "claude",
            routing.CATALOG[model][1],
            "",
            str(cwd),
            str(self.brief),
            exe=str(self.binary),
            timeout=timeout,
            fallback=fallback,
            requested=requested,
        )
        directory = registry.create(request)
        # Patch watchdog deadlines in the supervisor only, without changing production configuration.
        code = (
            "import sys; from pathlib import Path; from unittest.mock import patch; import any_agent as a; "
            "from delegate.worker import execute; "
            "p=patch.object(a.ClaudeHarness, 'limits', a.Limits(first_event_s=5, silence_s=3, grace_s=.5)); "
            "p.start(); execute(Path(sys.argv[1]))"
        )
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID=name, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
        err = registry.file(directory, "stderr.log").open("wb")
        self.addCleanup(err.close)
        proc = invoke(
            subprocess.Popen,
            [sys.executable, "-c", code, str(directory)],
            env=env,
            stderr=err,
            stdout=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )

        def cleanup():
            if proc.poll() is None:
                worker.stop(directory.name)
                proc.wait(timeout=5)

        self.addCleanup(cleanup)
        return registry, directory, proc

    def event(self, name: str, kind: str) -> Path:
        return self.control / f"{name}.{kind}"

    def started(self, name: str):
        wait_for(lambda: self.event(name, "start").exists())

    def release(self, name: str):
        self.event(name, "release").touch()

    def queued(self, run: Run):
        registry, directory, _proc = run
        return wait_for(lambda: registry.status(directory.name).get("reason"))

    def done(self, run: Run):
        registry, directory, proc = run
        self.assertEqual(proc.wait(timeout=8), 0, registry.file(directory, "stderr.log").read_text())
        result = registry.read(directory, "result.json")
        self.assertEqual(result["state"], "done", result)
        self.assertIsNone(registry.status(directory.name).get("reason"))

    def test_one_provider_serializes_across_owners_and_queue_is_visible_without_watchdog(self):
        first = self.start("first")
        self.started("first")
        second = self.start("second", "haiku", timeout=0.5)
        reason = self.queued(second)
        self.assertEqual(reason, "queued: provider local busy (1 of 1)")
        registry, directory, _proc = second
        row = registry.status(directory.name)
        self.assertEqual(row["state"], "launching")
        self.assertIsNone(row["started_at"])
        self.assertIn(reason, describe(row))
        self.assertIn(reason, sessions_text([row]))
        console_row = console.Data(registry).row(row)
        self.assertIn(reason, console_row["problems"])
        self.assertTrue(console_row["title"].startswith(reason))
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(wait(directory.name, 0.6), 2)
        self.assertIn(reason, output.getvalue())
        self.assertFalse(self.event("second", "start").exists())
        self.release("second")
        self.release("first")
        self.done(first)
        self.done(second)
        self.assertGreaterEqual(float(self.event("second", "start").read_text()), float(self.event("first", "end").read_text()))

    def test_queued_explicit_model_keeps_requested_pair(self):
        first = self.start("first")
        self.started("first")
        second = self.start("second", "haiku", requested="HAIKU", fallback=(routing.CATALOG["sonnet"],))
        reason = self.queued(second)
        registry, directory, _proc = second
        row = registry.status(directory.name)
        self.assertIn("queued: provider local busy", reason)
        self.assertEqual(row["requested"], "HAIKU")
        self.assertEqual(row["requested_model"], routing.CATALOG["haiku"][1])
        self.assertFalse(self.event("second", "start").exists())
        self.release("second")
        self.release("first")
        self.done(first)
        self.done(second)
        result = registry.read(directory, "result.json")
        self.assertEqual(len(result["attempts"]), 1)
        self.assertEqual(result["model"], routing.CATALOG["haiku"][1])
        self.assertEqual(self.event("second", "model").read_text(), routing.CATALOG["haiku"][1])
        self.assertEqual(registry.request(directory).requested, "HAIKU")

    def test_supervisor_sigkill_releases_slot(self):
        # The fake sends SIGKILL to its own supervisor and exits immediately.
        killed = self.start("kill")
        self.started("kill")
        second = self.start("after")
        self.queued(second)
        self.release("kill")
        self.assertEqual(killed[2].wait(timeout=8), -signal.SIGKILL)
        self.started("after")
        self.assertFalse(self.event("kill", "end").exists(), "a child inherited the provider lock")
        wait_for(lambda: self.event("kill", "end").exists())
        self.release("after")
        self.done(second)

    def test_queued_stop_publishes_stopped_without_starting_or_holding_a_slot(self):
        first = self.start("first")
        self.started("first")
        second = self.start("second")
        self.queued(second)
        began = time.monotonic()
        self.assertEqual(worker.stop(second[1].name), {"processes": [], "survivors": [], "uncertain": False})
        self.assertEqual(second[2].wait(timeout=3), 0)
        self.assertLess(time.monotonic() - began, 2)
        self.assertEqual(second[0].read(second[1], "result.json")["state"], "stopped")
        self.assertFalse(self.event("second", "start").exists())
        self.release("first")
        self.done(first)
        third = self.start("third")
        self.started("third")
        self.release("third")
        self.done(third)

    def test_different_providers_and_unconfigured_models_overlap(self):
        self.models({"local": {"parallel": 1, "models": ["sonnet"]}, "other": {"parallel": 1, "models": ["haiku"]}})
        self.check_overlap()

    def test_unconfigured_model_is_unaffected(self):
        self.models({"local": {"parallel": 1, "models": ["sonnet"]}})
        self.check_overlap()

    def test_parallel_two_admits_two_and_queues_third(self):
        self.models({"local": {"parallel": 2, "models": ["sonnet", "haiku"]}})
        self.check_overlap(third=True)

    def check_overlap(self, third: bool = False):
        first = self.start("first")
        self.started("first")
        second = self.start("second", "haiku")
        self.started("second")
        self.assertFalse(self.event("first", "end").exists())
        extra = None
        if third:
            extra = self.start("third")
            self.assertEqual(self.queued(extra), "queued: provider local busy (2 of 2)")
            self.assertFalse(self.event("third", "start").exists())
            self.release("third")
        self.release("first")
        self.release("second")
        self.done(first)
        self.done(second)
        if extra is not None:
            self.done(extra)
        self.assertLess(float(self.event("second", "start").read_text()), float(self.event("first", "end").read_text()))

    def test_slot_is_retained_for_same_provider_fallback_and_released_on_switch(self):
        self.models({"local": {"parallel": 1, "models": ["sonnet", "haiku"]}, "other": {"parallel": 1, "models": ["opus"]}})
        registry = Registry()
        request = Request("claude", routing.CATALOG["sonnet"][1], "", str(self.home), str(self.brief))
        directory = registry.create(request)
        with closing(limits.Slots(registry, directory)) as slots:
            self.assertTrue(slots.acquire(request))
            stream = slots.stream
            if stream is None:
                self.fail("provider must hold a slot")
            self.assertTrue(slots.acquire(replace(request, model=routing.CATALOG["haiku"][1])))
            self.assertIs(slots.stream, stream)
            self.assertTrue(slots.acquire(replace(request, model=routing.CATALOG["opus"][1])))
            self.assertTrue(stream.closed)
            with (registry.root / "limits/local.0.lock").open("ab") as available:
                fcntl.flock(available, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertTrue(slots.acquire(replace(request, model="uncapped")))
            self.assertIsNone(slots.stream)

    def test_config_is_strict_and_normalizes_aliases_and_model_ids(self):
        bad: list[object] = [
            {"p": {"parallel": 0, "models": ["sonnet"]}},
            {"p": {"parallel": True, "models": ["sonnet"]}},
            {"p": {"parallel": 1.5, "models": ["sonnet"]}},
            {"p": {"parallel": 1, "models": ["typo"]}},
            {"p": {"parallel": 1, "models": [None]}},
            {"p": {"parallel": 1, "models": "sonnet"}},
            {"../p": {"parallel": 1, "models": ["sonnet"]}},
            {"p": {"parallel": 1, "models": [], "extra": 0}},
            {"p": {"parallel": 1}},
            {"p": []},
            [],
            {"p": {"parallel": 1, "models": ["sonnet"]}, "q": {"parallel": 1, "models": ["claude-sonnet-5-5"]}},
        ]
        for providers in bad:
            with self.subTest(providers=providers):
                self.models(providers)
                with self.assertRaises(ValueError):
                    routing.settings()
        self.models({"m5": {"parallel": 1, "models": ["QWEN", "m5/qwen4-uncensored", "pi:custom/id"]}})
        expected = {("pi", model): ("m5", 1) for model in ("m5/qwen4-oq4e", "m5/qwen4-uncensored", "custom/id")}
        self.assertEqual(routing.settings()[2], expected)
