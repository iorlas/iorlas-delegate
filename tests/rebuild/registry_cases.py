"""Machine-wide discovery and reboot controls, with explicit native identity fixtures."""

from __future__ import annotations

import contextlib
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import override
from unittest.mock import patch
from uuid import UUID

import any_agent as agent
from any_agent import events
from any_agent.procs import Worker
from any_agent.readiness import Readiness
from hermetic import HANG_CAP
from sessions import session_record
from stream_proc import ProcessObservation

from delegate import harnesses
from delegate.__main__ import main
from delegate.process import invoke
from delegate.records import ProcessIdentity, wire_session
from delegate.registry import Record, Registry, Request
from delegate.worker import ActivitySink, execute, stop

ROOT = Path(__file__).resolve().parents[2]
IDENTITY: ProcessIdentity = {"pid": 7654321, "pgid": 7654321, "start": "123.456", "boot": "previous-boot"}


class MachineRegistry(unittest.TestCase):
    @override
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
                "CLAUDE_CODE_HOST_SESSION_ID": "local_host",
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
        self.identities = patch("delegate.registry.identity", return_value=IDENTITY.copy())
        self.identities.start()
        self.addCleanup(self.identities.stop)
        self.brief = self.home / "brief"
        self.brief.write_text("fixture")
        self.request = Request("claude", "requested", "high", str(self.home), str(self.brief))
        self.registry = Registry()

    def create(self, parent: str = "parent_a", state: str = "running"):
        registry = Registry(parent)
        directory = registry.create(self.request)
        registry.update(
            directory,
            **session_record(state=state, supervisor=IDENTITY.copy(), worker=IDENTITY.copy(), started_at=10.0, vendor_ref="resume-me"),
        )
        return registry, directory

    def test_final_publication_reconciles_and_retries_uncertain_writes(self):
        for name in ("state.json", "result.json"):
            for landed in (False, True):
                with self.subTest(name=name, landed=landed):
                    registry, directory = self.create()
                    original = registry.put
                    calls: list[str] = []

                    def put(
                        folder: Path,
                        filename: str,
                        value: Record,
                        name: str = name,
                        calls: list[str] = calls,
                        landed: bool = landed,
                        original: Callable[[Path, str, Record], None] = original,
                    ):
                        if filename == name:
                            calls.append(filename)
                            if len(calls) == 1:
                                if landed:
                                    original(folder, filename, value)
                                raise OSError("uncertain publication")
                        original(folder, filename, value)

                    with patch.object(registry, "put", side_effect=put):
                        registry.finish(directory, session_record(state="done", summary={"text": "answer"}))
                    self.assertEqual(len(calls), 1 if landed else 2)
                    self.assertEqual(registry.status(directory.name)["liveness"]["state"], "done")
                    self.assertEqual(registry.read(directory, "result.json")["result"]["summary"]["text"], "answer")

    def test_failed_final_publication_records_error_and_unknown_state(self):
        registry, directory = self.create()
        original = registry.put

        def put(folder: Path, name: str, value: Record):
            if name == "result.json":
                raise OSError("disk full")
            original(folder, name, value)

        with patch.object(registry, "put", side_effect=put), self.assertRaisesRegex(OSError, "disk full"):
            registry.finish(directory, session_record(state="done"))
        state = registry.read(directory, "state.json")
        self.assertEqual(state["liveness"]["state"], "unknown")
        self.assertEqual(state["result"]["persistence_errors"], ["publish: disk full"])
        self.assertFalse((directory / "result.json").exists())

    def test_state_parts_are_persisted_and_public_projection_stays_flat(self):
        registry, directory = self.create()
        stored = json.loads((directory / "state.json").read_text())
        self.assertEqual(set(stored), {"identity", "launch", "liveness", "result", "usage"})
        self.assertEqual(stored["identity"]["parent_id"], registry.parent)
        self.assertEqual(stored["launch"]["harness"], self.request.harness)
        self.assertEqual(stored["liveness"]["state"], "running")
        registry.finish(directory, session_record(state="done", summary={"text": "answer"}))
        row = registry.status(directory.name)
        public = wire_session(row)
        self.assertEqual(public["session_id"], directory.name)
        self.assertEqual(public["state"], "done")
        self.assertEqual(public["harness"], self.request.harness)
        self.assertNotIn("liveness", public)

    def test_old_flat_records_are_skipped_with_a_visible_format_reason(self):
        registry, directory = self.create()
        (directory / "state.json").write_text('{"state":"running","session_id":"old"}')
        self.assertEqual(registry.list(), [])
        self.assertIn("unsupported session format", registry.corrupt[directory.name])
        self.assertEqual(registry.recent(0), ([], 0))
        self.assertIn("unsupported session format", registry.corrupt[directory.name])

    def test_old_binding_fields_are_skipped_with_a_visible_format_reason(self):
        registry, directory = self.create()
        stored = json.loads((directory / "state.json").read_text())
        for part, current, old in (
            ("identity", "route", "license_set"),
            ("launch", "lane_name", "license_name"),
            ("launch", "lane_kind", "license_kind"),
        ):
            with self.subTest(field=old):
                raw = {name: dict(value) for name, value in stored.items()}
                raw[part][old] = raw[part].pop(current)
                (directory / "state.json").write_text(json.dumps(raw))
                self.assertEqual(registry.list(), [])
                self.assertIn("unsupported session format", registry.corrupt[directory.name])

    def test_harness_validation_uses_shared_names(self):
        with patch.dict("delegate.harnesses.ADAPTERS", {"fixture": harnesses.ADAPTERS["claude"]}, clear=True):
            with self.assertRaisesRegex(ValueError, "unknown harness"):
                self.registry.create(self.request)
            request = Request(**(self.request.__dict__ | {"harness": "fixture"}))
            directory = self.registry.create(request)
        self.assertEqual(json.loads(self.registry.file(directory, "request.json").read_text())["harness"], "fixture")

    def test_list_all_and_parent_filter_same_cwd(self):
        a, first = self.create()
        b, second = self.create("parent_b")
        with patch("delegate.registry.observe_owned", return_value=ProcessObservation("matching")):
            rows = self.registry.list_all()
            self.assertEqual({r["identity"]["session_id"] for r in rows}, {first.name, second.name})
            self.assertEqual({r["identity"]["parent_id"] for r in rows}, {"parent_a", "parent_b"})
            self.assertEqual([r["identity"]["session_id"] for r in a.list()], [first.name])
            self.assertEqual([r["identity"]["session_id"] for r in a.list(parent="parent_b")], [second.name])
            self.assertEqual(len(b.list(parent="parent_a")), 1)

    def test_boot_mismatch_interrupts_running_and_launching_keeps_ref(self):
        for state in ("running", "launching"):
            with self.subTest(state=state):
                registry, directory = self.create(state=state)
                # Exercise real observe_owned's boot comparison; only the OS boot query is injected.
                with patch("stream_proc.owned.proctable.boot_id", return_value="new-boot"):
                    record = next(r for r in registry.list_all() if r["identity"]["session_id"] == directory.name)
                self.assertEqual(record["liveness"]["state"], "interrupted")
                self.assertEqual(record["result"]["vendor_ref"], "resume-me")
                self.assertIsNone(record["liveness"]["ended_at"])
                self.assertFalse((directory / "result.json").exists())
                self.assertEqual(registry.read(directory, "state.json")["liveness"]["state"], "interrupted")

    def test_enumeration_skips_stray_directories_and_files(self):
        registry, directory = self.create()
        registry.finish(directory, session_record(state="done"))
        (registry.base / "stray").mkdir()
        (registry.base / "stray-file").write_text("fixture")
        invalid = registry.base / "invalid session"
        invalid.mkdir()
        (invalid / "state.json").write_text("{}")
        (registry.base / "invalid file").write_text("fixture")
        owners = registry.root / "sessions"
        (owners / "invalid owner").mkdir()
        (owners / "stray-file").write_text("fixture")
        self.assertEqual(registry.parents(), [registry.parent])
        for rows in (registry.list(), registry.list_all()):
            self.assertEqual([row["identity"]["session_id"] for row in rows], [directory.name])
        scoped, located = registry.locate(directory.name)
        self.assertEqual(scoped.parent, registry.parent)
        self.assertEqual(located, directory)

    def test_gone_and_reused_process_are_interrupted(self):
        for kind in ("gone", "different_process"):
            registry, directory = self.create()
            with patch("delegate.registry.observe_owned", return_value=ProcessObservation(kind)):
                with patch("delegate.registry.time.time", return_value=100):
                    first = registry.status(directory.name)
                self.assertEqual(first["liveness"]["state"], "running" if kind == "gone" else "interrupted")
                with patch("delegate.registry.time.time", return_value=102):
                    self.assertEqual(registry.status(directory.name)["liveness"]["state"], "interrupted")

    def test_unreadable_boot_is_unknown_and_rechecked_on_list(self):
        registry, _directory = self.create()
        with patch("stream_proc.owned.proctable.boot_id", return_value=None):
            self.assertEqual(registry.list()[0]["liveness"]["state"], "unknown")
        with patch("stream_proc.owned.proctable.boot_id", return_value="new-boot"):
            self.assertEqual(registry.list()[0]["liveness"]["state"], "interrupted")

    def test_dead_harness_allows_bounded_supervisor_finalization(self):
        registry, directory = self.create()
        with patch("delegate.registry.observation", side_effect=["matching", "gone"] * 3):
            with patch("delegate.registry.time.time", return_value=100):
                self.assertEqual(registry.status(directory.name)["liveness"]["state"], "running")
            with patch("delegate.registry.time.time", return_value=105):
                self.assertEqual(registry.status(directory.name)["liveness"]["state"], "running")
            with patch("delegate.registry.time.time", return_value=160):
                self.assertEqual(registry.status(directory.name)["liveness"]["state"], "interrupted")

    def test_exit_result_race_never_persists_interrupted(self):
        for seen in (("gone", "gone"), ("matching", "gone")):
            registry, directory = self.create()
            with patch("delegate.registry.observation", side_effect=seen), patch("delegate.registry.time.time", return_value=100):
                self.assertEqual(registry.status(directory.name)["liveness"]["state"], "running")
                self.assertNotEqual(registry.read(directory, "state.json")["liveness"]["state"], "interrupted")
            with patch("delegate.registry.time.time", return_value=100.1):
                registry.finish(directory, session_record(state="done", summary={"text": "finished"}))
            with patch("delegate.registry.time.time", return_value=100.2):
                self.assertEqual(registry.status(directory.name)["liveness"]["state"], "done")
            self.assertNotIn("interrupted_at", registry.read(directory, "state.json"))

    def test_recovered_process_clears_dead_observation(self):
        registry, directory = self.create()
        for now, observed, expected in (
            (100, "gone", "running"),
            (101, "matching", "running"),
            (102, "gone", "running"),
            (104, "gone", "interrupted"),
        ):
            with patch("delegate.registry.observation", return_value=observed), patch("delegate.registry.time.time", return_value=now):
                self.assertEqual(registry.status(directory.name)["liveness"]["state"], expected)

    def test_result_is_required_and_wins_over_stale_process(self):
        registry, directory = self.create(state="done")
        with patch("delegate.registry.observe_owned", return_value=ProcessObservation("matching")):
            self.assertEqual(registry.status(directory.name)["liveness"]["state"], "unknown")
        registry.finish(directory, session_record(state="done", transcript={"path": None, "unavailable": "fixture"}))
        with patch("delegate.registry.observe_owned", side_effect=AssertionError("completed record needs no live process")):
            self.assertEqual(registry.list()[0]["liveness"]["state"], "done")

    def test_info_view_contains_persisted_context_and_result(self):
        registry, directory = self.create()
        transcript = {"path": str(directory / "transcript.txt"), "unavailable": None}
        registry.finish(directory, session_record(state="done", actual_model="resolved", actual_effort="low", transcript=transcript))
        info = registry.list_all()[0]
        expected = {
            "parent_id": "parent_a",
            "host_session_id": "local_host",
            "cwd": str(self.home.resolve()),
            "harness": "claude",
            "model": "requested",
            "effort": "high",
            "actual_model": "resolved",
            "actual_effort": "low",
            "brief": str(directory / "brief.txt"),
            "session_dir": str(directory),
            "started_at": 10.0,
            "supervisor": IDENTITY,
            "worker": IDENTITY,
            "transcript": transcript,
        }
        for key, value in expected.items():
            self.assertEqual(wire_session(info)[key], value, key)
        self.assertIsInstance(info["liveness"]["ended_at"], float)
        os.environ.pop("CLAUDE_CODE_HOST_SESSION_ID")
        other = registry.create(self.request)
        self.assertIsNone(registry.read(other, "state.json")["identity"]["host_session_id"])

    def test_cross_parent_stop_validates_both_identities(self):
        registry, directory = self.create("parent_b")
        with (
            patch("delegate.worker.observe_owned", return_value=ProcessObservation("matching")) as observe,
            patch("delegate.worker.stop_pid", return_value=()) as stopping,
        ):
            report = stop(directory.name)
        self.assertEqual(observe.call_count, 2)
        self.assertEqual(stopping.call_count, 2)
        stopping.assert_called_with(IDENTITY["pid"], IDENTITY["start"])
        self.assertEqual(report["survivors"], [])
        self.assertTrue(registry.read(directory, "state.json")["liveness"]["stop_requested"])
        self.assertEqual(Registry().list(), [])

    def test_cross_parent_stop_after_reboot_never_signals(self):
        _registry, directory = self.create("parent_b")
        with patch("stream_proc.owned.proctable.boot_id", return_value="new-boot"), patch("delegate.worker.stop_pid") as stopping:
            report = stop(directory.name)
        stopping.assert_not_called()
        self.assertTrue(all(p["observation"] == "different_process" for p in report["processes"]))

    def test_ambiguous_id_refused_and_symlink_escape_refused(self):
        _registry, directory = self.create()
        b = Registry("parent_b")
        duplicate = b.path(directory.name)
        duplicate.mkdir(parents=True)
        b.put(duplicate, "state.json", {"state": "launching"})
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            stop(directory.name)
        (self.registry.root / "sessions/escape").symlink_to(self.home, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.registry.list_all()

    def test_cli_machine_view_and_current_scope_without_mcp_host(self):
        for parent in ("parent_a", "parent_b"):
            registry, directory = self.create(parent)
            registry.finish(directory, session_record(state="done"))
        command = [sys.executable, "-m", "delegate", "sessions"]
        run = invoke(subprocess.run, [*command, "--all", "--json"], capture_output=True, text=True, env=dict(os.environ), timeout=HANG_CAP)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual({r["parent_id"] for r in json.loads(run.stdout)}, {"parent_a", "parent_b"})
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(["sessions", "--json"]), 0)
        self.assertEqual({r["parent_id"] for r in json.loads(output.getvalue())}, {"parent_a"})

    def test_cli_stop_survivors_are_visible_and_nonzero(self):
        _registry, directory = self.create()
        output = io.StringIO()
        with (
            patch("delegate.server.worker.stop", return_value={"survivors": [123], "uncertain": False}),
            patch("delegate.server.Manage.start"),
            contextlib.redirect_stderr(output),
        ):
            self.assertEqual(main(["stop", directory.name]), 1)
        self.assertIn("survivors=[123]", output.getvalue())

    def test_claude_result_ref_is_persisted_without_ref_event(self):
        directory = self.registry.create(self.request)
        fixtures = runpy.run_path(str(ROOT / "tests/fakes/fake_agent.py"))

        def run(harness: agent.Harness, spec: agent.LaunchSpec, timeout: float, hooks: agent.RunHooks, **kwargs: object):
            if hooks.started is None:
                raise AssertionError
            hooks.started(Worker(pid=IDENTITY["pid"], pgid=IDENTITY["pgid"], start=IDENTITY["start"], boot=IDENTITY["boot"]))
            registered = self.registry.read(directory, "state.json")
            self.assertEqual(registered["result"]["vendor_ref"], str(UUID(registered["liveness"]["attempt_id"])))
            for message in (fixtures["TOOL"], fixtures["RESULT"]):
                parsed = harness.parse_line(json.dumps(message))
                self.assertFalse(any(isinstance(event, events.Started) for event in parsed))
            summary = harness.summary(0, "", "", None, False)
            self.assertEqual(summary.res["ref"], "fake-1")
            return agent.RunOutcome(rc=0, summary=summary)

        with (
            patch("delegate.worker.identity", return_value=IDENTITY.copy()),
            patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/claude"))),
            patch("delegate.worker.agent.run", side_effect=run),
        ):
            execute(directory)
        self.assertEqual(self.registry.read(directory, "state.json")["result"]["vendor_ref"], "fake-1")
        self.assertEqual(self.registry.read(directory, "result.json")["result"]["vendor_ref"], "fake-1")

    def test_ref_hook_is_durable_and_survives_missing_summary_ref(self):
        directory = self.registry.create(self.request)

        def run(harness: agent.Harness, spec: agent.LaunchSpec, timeout: float, hooks: agent.RunHooks, **kwargs: object):
            if hooks.started is None:
                raise AssertionError
            hooks.started(Worker(pid=IDENTITY["pid"], pgid=IDENTITY["pgid"], start=IDENTITY["start"], boot=IDENTITY["boot"]))
            if hooks.ref is None:
                raise AssertionError
            hooks.ref("live-ref")
            self.assertEqual(self.registry.read(directory, "state.json")["result"]["vendor_ref"], "live-ref")
            return agent.RunOutcome(rc=0, summary=agent.Summary(rc=0))

        with (
            patch("delegate.worker.identity", return_value=IDENTITY.copy()),
            patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/claude"))),
            patch("delegate.worker.agent.run", side_effect=run),
        ):
            execute(directory)
        self.assertEqual(self.registry.read(directory, "state.json")["result"]["vendor_ref"], "live-ref")

    def test_ref_persistence_failure_does_not_interrupt_stream(self):
        directory = self.registry.create(self.request)

        def run(
            harness: agent.Harness, spec: agent.LaunchSpec, timeout: float, hooks: agent.RunHooks, *, live: ActivitySink, **kwargs: object
        ):
            if hooks.started is None:
                raise AssertionError
            hooks.started(Worker(pid=IDENTITY["pid"], pgid=IDENTITY["pgid"], start=IDENTITY["start"], boot=IDENTITY["boot"]))
            with patch.object(Registry, "update", side_effect=OSError("disk full")):
                if hooks.ref is None:
                    raise AssertionError
                hooks.ref("live-ref")
            live.feed(events.Msg(text="Answer after ref", final=True))
            return agent.RunOutcome(rc=0, summary=agent.Summary(rc=0, text="Answer after ref"))

        with (
            patch("delegate.worker.identity", return_value=IDENTITY.copy()),
            patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/claude"))),
            patch("delegate.worker.agent.run", side_effect=run),
        ):
            execute(directory)
        result = self.registry.read(directory, "result.json")
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertEqual(result["result"]["summary"]["text"], "Answer after ref")
        self.assertEqual(result["result"]["persistence_errors"], ["ref: disk full"])
        self.assertEqual(result["result"]["attempts"][0]["result"]["persistence_errors"], ["ref: disk full"])
        self.assertIn("Answer after ref", (directory / "activity.jsonl").read_text())

    def test_finished_status_needs_no_lock_or_write(self):
        registry, directory = self.create()
        registry.finish(directory, session_record(state="done"))
        with (
            patch.object(registry, "lock", side_effect=AssertionError("finished session lock")),
            patch.object(registry, "put", side_effect=AssertionError("finished session write")),
        ):
            self.assertEqual(registry.status(directory.name)["liveness"]["state"], "done")

    def test_healthy_reconcile_does_not_rewrite_timestamp(self):
        registry, directory = self.create()
        before = registry.read(directory, "state.json")
        with patch("delegate.registry.observation", return_value="matching"), patch.object(registry, "put") as write:
            after = registry.status(directory.name)
        write.assert_not_called()
        self.assertEqual(after["liveness"]["updated_at"], before["liveness"]["updated_at"])

    def test_full_id_locate_does_not_enumerate_sessions(self):
        registry, directory = self.create()
        original = Registry.directories

        def directories(scoped: Registry, root: Path) -> list[Path]:
            self.assertEqual(root, scoped.root / "sessions")
            return original(scoped, root)

        with patch.object(Registry, "directories", directories):
            self.assertEqual(registry.locate(directory.name)[1], directory)
