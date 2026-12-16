"""Quota fallback persists every attempt; transport and native custody use separate tests."""

import json
import os
import unittest
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast, override
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from any_agent.version import harness_version
from app_dirs import config_dir
from sessions import session_record

from delegate import console, evidence, harnesses, routing, worker
from delegate.records import wire_session
from delegate.registry import Record, Registry, Request
from delegate.server import describe, run_request
from delegate.task_status import session_line
from delegate.worker import agent

NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}


class Fallback(unittest.TestCase):
    @override
    def setUp(self):
        self.env = patch.dict(os.environ, {"DELEGATE_DATA_DIR": str(Path.home() / "data"), "CLAUDE_CODE_SESSION_ID": "parent"})
        self.env.start()
        self.addCleanup(self.env.stop)
        for target in ("delegate.registry.identity", "delegate.worker.identity"):
            mock = patch(target, return_value=NATIVE.copy())
            mock.start()
            self.addCleanup(mock.stop)
        self.registry = Registry()
        self.brief = Path.home() / "brief"
        self.brief.write_text("build the task")
        self.request = Request(
            "codex",
            "gpt-6.1-sol",
            "medium",
            str(Path.home()),
            str(self.brief),
            role="build",
            write=True,
            fallback=(routing.CATALOG["astra"], routing.CATALOG["opus"]),
        )
        self.real_harness = agent.ClaudeHarness

    def execute(
        self,
        summaries: list[agent.Summary],
        request: Request | None = None,
        readiness: Callable[[harnesses.Adapter, str, dict[str, str]], tuple[bool, str, Readiness]] | None = None,
    ):
        directory = self.registry.create(request or self.request)
        seen: list[tuple[agent.LaunchSpec, dict[str, object]]] = []

        def run(harness: agent.Harness, spec: agent.LaunchSpec, timeout: float, hooks: agent.RunHooks, **kwargs: object):
            seen.append((spec, kwargs))
            if hooks.started is None:
                raise AssertionError
            hooks.started(agent.procs.Worker(pid=NATIVE["pid"], pgid=NATIVE["pgid"], start=NATIVE["start"], boot=NATIVE["boot"]))
            return agent.RunOutcome(rc=summaries[0].rc, summary=summaries.pop(0))

        def make(name: harnesses.Adapter, env: dict[str, str], root: str):
            return (agent.CodexHarness if name is harnesses.ADAPTERS["codex"] else self.real_harness)(env=env)

        with (
            patch(
                "delegate.harnesses.Adapter.make",
                autospec=True,
                side_effect=make,
            ),
            patch(
                "delegate.harnesses.Adapter.ready",
                autospec=True,
                return_value=(True, "", Readiness(state="ready", executable="/fake/cli")),
                side_effect=readiness,
            ),
            patch("delegate.worker.agent.run", side_effect=run),
        ):
            worker.execute(directory)
        return directory, self.registry.read(directory, "result.json"), seen

    def test_codex_read_only_fallback_and_persisted_receipts(self):
        for role in ("scout", "think"):
            request = replace(self.request, role=role, write=False, sandbox="danger-full-access", fallback=(routing.CATALOG["luna"],))
            directory, result, seen = self.execute(
                [agent.Summary(rc=1, vendor="rate_limit_exceeded"), agent.Summary(rc=0, text="answer")], request
            )
            self.assertEqual(len(seen), 2, result)
            for spec, _kwargs in seen:
                self.assertEqual(spec.argv[spec.argv.index("-s") + 1], "read-only")
                self.assertIn('approval_policy="never"', spec.argv)
            self.assertEqual(result["launch"]["sandbox"], "read-only")
            self.assertEqual(self.registry.read(directory, "state.json")["launch"]["sandbox"], "read-only")
            for attempt in result["result"]["attempts"]:
                self.assertEqual(attempt["launch"]["sandbox"], "read-only")
                saved = self.registry.read(directory, "attempt-" + attempt["liveness"]["attempt_id"] + ".json")
                self.assertEqual(saved["launch"]["sandbox"], "read-only")
            row = self.registry.status(directory.name)
            self.assertTrue(all(a["launch"]["sandbox"] == "read-only" for a in row["result"]["attempts"]))
            self.assertEqual(console.Data(self.registry).session(directory.name)["sandbox"], "read-only")

    def test_codex_build_modes_survive_fallback_receipts_and_resume(self):
        for mode, sandbox in (("open", "danger-full-access"), ("sandboxed", "workspace-write")):
            with self.subTest(mode=mode):
                path = config_dir("delegate") / "models.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"sandbox": {"codex": mode}}))
                request = replace(routing.apply(self.request, routing.CATALOG["sol"]), fallback=(routing.CATALOG["astra"],))
                directory, result, seen = self.execute(
                    [agent.Summary(rc=1, vendor="rate_limit_exceeded"), agent.Summary(rc=0, text="answer")], request
                )
                self.assertEqual(len(seen), 2, result)
                for spec, _kwargs in seen:
                    self.assertEqual(spec.argv[spec.argv.index("-s") + 1], sandbox)
                    self.assertIn('approval_policy="never"', spec.argv)
                self.assertEqual(result["launch"]["sandbox"], sandbox)
                self.assertEqual(self.registry.read(directory, "state.json")["launch"]["sandbox"], sandbox)
                for attempt in result["result"]["attempts"]:
                    self.assertEqual(attempt["launch"]["sandbox"], sandbox)
                    saved = self.registry.read(directory, "attempt-" + attempt["liveness"]["attempt_id"] + ".json")
                    self.assertEqual(saved["launch"]["sandbox"], sandbox)
                row = self.registry.status(directory.name)
                self.assertTrue(all(a["launch"]["sandbox"] == sandbox for a in row["result"]["attempts"]))
                self.assertEqual(console.Data(self.registry).session(directory.name)["sandbox"], sandbox)
                self.assertIn("sandbox: " + sandbox, describe(row))
                self.assertIn("sandbox: " + sandbox, session_line(row))
                saved_request = self.registry.request(directory)
                self.assertEqual(saved_request.sandbox, sandbox)
                path.write_text(json.dumps({"sandbox": {"codex": "sandboxed" if mode == "open" else "open"}}))
                resumed = replace(saved_request, resume="saved", fallback=())
                _, resumed_result, resumed_seen = self.execute([agent.Summary(rc=0, text="answer")], resumed)
                self.assertIn(f'sandbox_mode="{sandbox}"', resumed_seen[0][0].argv)
                self.assertEqual(resumed_result["launch"]["sandbox"], sandbox)

    def test_codex_resume_clamps_saved_open_request_and_launch_failure_stops(self):
        request = replace(self.request, role="scout", write=False, resume="saved", sandbox="danger-full-access")
        _directory, result, seen = self.execute([agent.Summary(rc=0, text="answer")], request)
        self.assertIn('sandbox_mode="read-only"', seen[0][0].argv)
        raw = json.loads(self.registry.file(_directory, "request.json").read_text())
        raw["sandbox"] = "danger-full-access"
        self.registry.put(_directory, "request.json", raw)
        self.assertEqual(self.registry.request(_directory).sandbox, "read-only")
        with patch.object(agent.CodexHarness, "launch_spec", side_effect=ValueError("read-only unavailable")):
            _directory, result, seen = self.execute([], request)
        self.assertEqual(seen, [])
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertEqual(len(result["result"]["attempts"]), 1)
        self.assertEqual(result["result"]["attempts"][0]["launch"]["sandbox"], "read-only")

    def test_codex_falls_back_to_claude_for_every_role(self):
        for role in routing.ROLES:
            with self.subTest(role=role):
                request = replace(self.request, role=role, write=role == "build", fallback=(routing.CATALOG["opus"],))
                directory, result, seen = self.execute(
                    [agent.Summary(rc=1, vendor="rate_limit_exceeded"), agent.Summary(rc=0, text="answer")], request
                )
                self.assertEqual(len(seen), 2, result)
                self.assertEqual(result["liveness"]["state"], "done")
                self.assertEqual([a["launch"]["harness"] for a in result["result"]["attempts"]], ["codex", "claude"])
                self.assertEqual(result["launch"]["sandbox"], "open")
                self.assertEqual(self.registry.read(directory, "state.json")["launch"]["sandbox"], "open")
                self.assertNotIn("floor", json.loads(self.registry.file(directory, "request.json").read_text()))

    def test_fallback_uses_current_sandbox_setting(self):
        path = config_dir("delegate") / "models.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"sandbox": {"codex": "sandboxed"}}))
        request = replace(routing.apply(self.request, routing.CATALOG["sol"]), fallback=(routing.CATALOG["astra"],))
        path.write_text(json.dumps({"sandbox": {"codex": "open"}}))
        _, result, seen = self.execute([agent.Summary(rc=1, vendor="rate_limit_exceeded"), agent.Summary(rc=0)], request)
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertEqual([spec.argv[spec.argv.index("-s") + 1] for spec, _ in seen], ["workspace-write", "danger-full-access"])

    def test_unsupported_model_retains_version_and_complete_upgrade_advice(self):
        versions = harness_version("codex", "0.1.0", "0.2.0")
        probe = Readiness(state="ready", executable="/fake/cli", version="0.1.0", harness_version=versions)
        for reported in ("", "0.1.1"):
            with self.subTest(reported=reported):
                directory, result, seen = self.execute(
                    [agent.Summary(rc=1, vendor="model_not_found", harness_version=reported)],
                    readiness=lambda *args: (True, "", probe),
                )
                version = reported or "0.1.0"
                advice = f"model unsupported by codex {version}; upgrade: codex update; then retry"
                self.assertEqual(len(seen), 1)
                self.assertEqual(result["liveness"]["state"], "failed")
                self.assertEqual(result["result"]["harness_version"], version)
                self.assertEqual((result["result"]["harness_update"] or {})["latest"], "0.2.0")
                self.assertEqual((result["result"]["outcome"] or {})["reason"], "model_unsupported")
                self.assertEqual((result["result"]["outcome"] or {})["evidence"]["harness"], "codex")
                self.assertEqual((result["result"]["outcome"] or {})["evidence"]["upgrade"], "codex update")
                self.assertIn(advice, (result["result"]["outcome"] or {})["detail"])
                self.assertIn("model_not_found", (result["result"]["outcome"] or {})["detail"])
                self.assertEqual(result["result"]["attempts"][0]["result"]["harness_version"], version)
                row = self.registry.status(directory.name)
                self.assertEqual(row["result"]["harness_version"], version)
                self.assertIn(advice, evidence.result_text(row))
                api = console.Data(self.registry).row(row)
                self.assertEqual(api["harness_version"], version)
                self.assertTrue((api["harness_update"] or {})["behind"])

    def test_pi_unsupported_model_retains_pinned_advice_and_evidence(self):
        versions = harness_version("pi", None, "99.0.0")
        self.real_harness = agent.PiHarness
        self.request = replace(self.request, harness="pi", model="provider/model", sandbox="", fallback=())
        probe = Readiness(state="unverified", executable="/fake/pi", version=versions.pinned, harness_version=versions)
        with patch("any_agent.harnesses.pi.installed_version", return_value=versions.pinned):
            directory, result, seen = self.execute(
                [agent.Summary(rc=1, vendor="model_not_found")], readiness=lambda *args: (True, "", probe)
            )
        self.assertEqual(len(seen), 1, result)
        self.assertEqual((result["result"]["outcome"] or {})["evidence"]["upgrade"], versions.upgrade)
        self.assertIn(f"pinned by any-agent {versions.pinned}; a newer pi fails readiness", (result["result"]["outcome"] or {})["detail"])
        for saved in (
            wire_session(result),
            wire_session(result["result"]["attempts"][0]),
            console.Data(self.registry).row(self.registry.status(directory.name)),
        ):
            update = cast("Record", saved["harness_update"] or {})
            self.assertEqual(update["pinned"], versions.pinned)
            self.assertFalse(update["behind"])

    def test_limits_with_partial_work_fall_back_and_preserve_attempts(self):
        first = agent.Summary(rc=1, vendor="rate limit exceeded", work=True, text="edited a file", res={"ref": "old-ref"})
        second = agent.Summary(rc=1, vendor="insufficient credits", res={"ref": "second-ref"})
        final = agent.Summary(rc=0, text="done", model="actual", res={"ref": "final-ref"})
        directory, result, seen = self.execute([first, second, final])
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertEqual(result["identity"]["parent_id"], "parent")
        self.assertEqual([a["launch"]["harness"] for a in result["result"]["attempts"]], ["codex", "codex", "claude"])
        self.assertEqual([a["launch"]["model"] for a in result["result"]["attempts"]], ["gpt-6.1-sol", "gpt-6.3-astra", "claude-opus-5-5"])
        self.assertEqual(len({a["liveness"]["attempt_id"] for a in result["result"]["attempts"]}), 3)
        self.assertEqual(len(list(directory.glob("attempt-*.json"))), 3)
        self.assertIn("inspect existing work", seen[1][0].stdin)
        self.assertNotIn("edited a file", seen[1][0].stdin)
        self.assertIn("policy", seen[0][1])
        request = json.loads(self.registry.file(directory, "request.json").read_text())
        self.assertEqual(request["harness"], "claude")
        self.assertEqual(request["model"], "claude-opus-5-5")
        self.assertEqual(request["requested"], "")
        self.assertEqual(request["fallback"], [])
        self.assertEqual(self.registry.status(directory.name)["launch"]["model"], "claude-opus-5-5")
        self.assertEqual(self.registry.status(directory.name)["result"]["vendor_ref"], "final-ref")

    def test_cancellation_finalizes_session_after_attempt_and_cleanup(self):
        for cleanup_error in (None, OSError("cleanup failed")):
            directory = self.registry.create(self.request)
            harness = agent.CodexHarness(env=dict(os.environ))
            with (
                self.subTest(cleanup_error=cleanup_error),
                patch("delegate.harnesses.Adapter.make", return_value=harness),
                patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/cli"))),
                patch("delegate.worker.agent.run", side_effect=KeyboardInterrupt) as run,
                # Hook setup first clears stale overlay state; inject failure only at final cleanup.
                patch.object(harness, "cleanup", side_effect=[None, cleanup_error]) as cleanup,
                self.assertRaises(BaseExceptionGroup if cleanup_error else KeyboardInterrupt),
            ):
                worker.execute(directory)
            run.assert_called_once()
            self.assertEqual(cleanup.call_count, 2)
            harness.cleanup()
            result = self.registry.read(directory, "result.json")
            self.assertEqual(result["liveness"]["state"], "interrupted")
            self.assertEqual(len(result["result"]["attempts"]), 1)
            attempt = result["result"]["attempts"][0]
            self.assertEqual(self.registry.read(directory, "attempt-" + attempt["liveness"]["attempt_id"] + ".json"), attempt)
            self.assertEqual(len(attempt["result"]["attempt_problems"]), int(cleanup_error is not None))
            self.assertEqual(result["usage"]["tokens"], {"in": None, "cached": None, "out": None})

    def test_uncertain_attempt_write_is_reconciled_before_fallback(self):
        original = Registry.put
        for landed in (False, True):
            writes: list[str] = []

            def put(registry: Registry, directory: Path, name: str, value: Record, writes: list[str] = writes, landed: bool = landed):
                if name.startswith("attempt-") and not writes:
                    writes.append(name)
                    if landed:
                        original(registry, directory, name, value)
                    raise OSError("write outcome uncertain")
                original(registry, directory, name, value)

            summaries = [agent.Summary(rc=1, vendor="rate limit exceeded"), agent.Summary(rc=0, text="answer")]
            with self.subTest(landed=landed), patch.object(Registry, "put", put):
                _, result, seen = self.execute(summaries)
            self.assertEqual(result["liveness"]["state"], "done" if landed else "unknown")
            self.assertEqual(len(seen), 2 if landed else 1)
            self.assertEqual(result["result"]["attempts"][0]["result"]["attempt_problems"][0]["stage"], "persist")
            self.assertEqual(len(writes), 1)

    def test_two_attempt_usage_includes_failed_and_successful_work(self):
        first = agent.Summary(rc=1, vendor="rate limit exceeded", res={"tokens": {"in": 100, "cached": 60, "out": 20}})
        final = agent.Summary(rc=0, res={"tokens": {"in": 200, "cached": 80, "out": 30}, "cumulative": {"in": 900}})
        directory, result, _ = self.execute([first, final])
        expected = {"in": 300, "cached": 140, "out": 50}
        self.assertEqual(result["usage"]["tokens"], expected)
        row = self.registry.status(directory.name)
        self.assertEqual(row["usage"]["tokens"], expected)
        self.assertEqual([a["usage"]["tokens"]["in"] for a in row["result"]["attempts"]], [100, 200])
        self.assertEqual([a["liveness"]["state"] for a in row["result"]["attempts"]], ["failed", "done"])

    def test_fresh_and_two_resumes_count_only_each_invocation(self):
        rows = []
        for index, (amount, cumulative) in enumerate(((100, 100), (50, 150), (25, 175))):
            counts = {"in": amount, "cached": amount // 5, "out": amount // 5}
            summary = agent.Summary(
                rc=0,
                text="answer",
                res={"tokens": counts, "cumulative": {"in": cumulative, "cached": cumulative // 5, "out": cumulative // 5}},
            )
            request = replace(self.request, fallback=(), resume="same-thread" if index else None)
            directory, result, seen = self.execute([summary], request)
            self.assertEqual(result["usage"]["tokens"], counts)
            row = self.registry.status(directory.name)
            self.assertEqual(row["usage"]["tokens"], counts)
            self.assertEqual(row["result"]["attempts"][0]["usage"]["tokens"], counts)
            self.assertEqual(console.Data(self.registry).row(row)["tokens"], counts)
            if index:
                self.assertIn("same-thread", seen[0][0].argv)
            rows.append(row)
        data = console.Data(self.registry)
        with patch.object(data, "sessions", return_value=rows):
            spend = data.spend()
        self.assertEqual(spend["totals"]["in"], 175)
        self.assertEqual(spend["rows"][0]["in"], 175)

    def test_unknown_invocation_does_not_use_cumulative_or_zero(self):
        summary = agent.Summary(rc=0, res={"cumulative": {"in": 1000, "cached": 500, "out": 50}})
        directory, result, _ = self.execute([summary], replace(self.request, resume="same-thread", fallback=()))
        self.assertEqual(result["usage"]["tokens"], {"in": None, "cached": None, "out": None})
        row = self.registry.status(directory.name)
        self.assertIsNone(console.Data(self.registry).row(row)["tokens"])
        data = console.Data(self.registry)
        with patch.object(data, "sessions", return_value=[row]):
            spend = data.spend()
        self.assertIsNone(spend["totals"]["in"])
        self.assertEqual(spend["totals"]["unknown_sessions"], 1)

    def test_interrupted_resume_keeps_invocation_lower_bound(self):
        directory = self.registry.create(replace(self.request, resume="same-thread", fallback=()))
        harness = agent.CodexHarness(env=dict(os.environ))
        summary = agent.Summary(
            rc=None,
            res={"tokens": {"in": 30, "cached": 10, "out": 5}, "cumulative": {"in": 130}, "usage_incomplete": True},
        )
        with (
            patch("delegate.harnesses.Adapter.make", return_value=harness),
            patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/cli"))),
            patch("delegate.worker.agent.run", return_value=agent.RunOutcome(rc=None, stop="interrupt", summary=summary)),
        ):
            worker.execute(directory)
        result = self.registry.read(directory, "result.json")
        self.assertEqual(result["liveness"]["state"], "interrupted")
        self.assertEqual(result["usage"]["tokens"], {"in": 30, "cached": 10, "out": 5})
        self.assertTrue(result["usage"]["accounting"]["usage_incomplete"])

    def test_incomplete_usage_is_persisted_and_missing_attempt_poison_totals(self):
        first = agent.Summary(rc=1, vendor="rate limit exceeded", res={"tokens": {"in": 100, "out": 20}, "usage_incomplete": True})
        final = agent.Summary(rc=0, res={"tokens": {"in": 200, "cached": 80, "out": 30}, "usage_incomplete": False})
        directory, result, _ = self.execute([first, final])
        self.assertEqual(result["usage"]["tokens"], {"in": 300, "cached": None, "out": 50})
        self.assertTrue(result["usage"]["accounting"]["usage_incomplete"])
        rows = self.registry.status(directory.name)["result"]["attempts"]
        self.assertEqual([a["usage"]["accounting"]["usage_incomplete"] for a in rows], [True, False])
        attempt_file = "attempt-" + result["result"]["attempts"][0]["liveness"]["attempt_id"] + ".json"
        self.assertTrue(self.registry.read(directory, attempt_file)["usage"]["accounting"]["usage_incomplete"])
        _, missing, _ = self.execute([agent.Summary(rc=1, vendor="rate limit exceeded"), final])
        self.assertEqual(missing["usage"]["tokens"], {"in": None, "cached": None, "out": None})
        self.assertTrue(missing["usage"]["accounting"]["usage_incomplete"])
        _, marker_only, _ = self.execute([agent.Summary(rc=0, res={"usage_incomplete": True})])
        self.assertTrue(marker_only["usage"]["accounting"]["usage_incomplete"])
        self.assertEqual(marker_only["usage"]["tokens"], {"in": None, "cached": None, "out": None})

    def test_policy_findings_words_merge_across_attempts_before_summary_cap(self):
        request = replace(self.request, role="scout", write=False, fallback=(routing.CATALOG["astra"],))
        directory = self.registry.create(request)
        groups = [["awk", "python3", "node", "ruby", "perl", "lua"], ["python3", "go", "awk"]]
        results = [
            session_record(
                state="failed" if i == 0 else "done",
                stops=[],
                persistence_errors=[],
                outcome={"reason": "rate_limited"} if i == 0 else None,
                policy_findings=words,
                problems=evidence.policy_problems(words),
            )
            for i, words in enumerate(groups)
        ]
        with (
            patch("delegate.worker.run_attempt", side_effect=results),
            patch("delegate.worker.git.snapshot", return_value={"unavailable": "fixture"}),
            patch("delegate.worker.notify"),
        ):
            worker.execute(directory)
        result = self.registry.read(directory, "result.json")
        self.assertEqual(
            result["result"]["problems"],
            [
                "command policy findings: awk, python3, node, ruby, perl +2 more",
            ],
        )
        self.assertEqual([attempt["result"]["policy_findings"] for attempt in result["result"]["attempts"]], groups)
        self.assertEqual((result["result"]["attempts"][0]["result"]["outcome"] or {})["reason"], "rate_limited")

    def test_candidates_becoming_unavailable_are_recorded_and_skipped(self):
        def ready(harness: harnesses.Adapter, model: str, env: dict[str, str]):
            return model == "claude-opus-5-5", "login expired", Readiness(state="ready", executable="/fake/cli")

        directory, result, seen = self.execute([agent.Summary(rc=0, res={"ref": "last-ref"})], readiness=ready)
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertEqual(len(seen), 1)
        self.assertEqual(
            [(a["result"]["outcome"] or {})["reason"] for a in result["result"]["attempts"][:-1]],
            ["unavailable", "unavailable"],
        )
        self.assertIn("login expired", seen[0][0].stdin)
        self.assertEqual(self.registry.status(directory.name)["result"]["vendor_ref"], "last-ref")

    def test_explicit_quota_failure_never_falls_back(self):
        for vendor, reason in (("rate limit exceeded", "rate_limited"), ("insufficient credits", "credit_exhausted")):
            with self.subTest(reason=reason):
                with patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/cli"))):
                    request = run_request({"role": "build", "model": "opus"}, str(Path.home()))
                self.assertEqual(request.fallback, ())
                # Even a malformed persisted queue must not override an explicit request.
                request = replace(request, brief=str(self.brief), fallback=(routing.CATALOG["sol"],))
                directory, result, seen = self.execute([agent.Summary(rc=1, vendor=vendor)], request)
                self.assertEqual(result["liveness"]["state"], "failed")
                self.assertEqual((result["result"]["outcome"] or {})["reason"], reason)
                self.assertEqual([a["launch"]["model"] for a in result["result"]["attempts"]], [routing.CATALOG["opus"][1]])
                self.assertEqual(len(seen), 1)
                self.assertEqual(self.registry.request(directory).requested, "opus")

    def test_explicit_model_invariant_rejects_wrong_pair_before_execution(self):
        for harness, model in (routing.CATALOG["astra"], ("claude", self.request.model)):
            with self.subTest(harness=harness, model=model):
                request = replace(self.request, requested="sol", harness=harness, model=model)
                _, result, seen = self.execute([], request)
                self.assertEqual(seen, [])
                self.assertEqual(result["liveness"]["state"], "failed")
                self.assertEqual(len(result["result"]["attempts"]), 1)
                self.assertIn("explicit model sol cannot launch as", str(result["result"]["attempt_problems"]))

    def test_explicit_model_becoming_unready_does_not_fall_back(self):
        request = replace(self.request, requested="sol")
        _, result, seen = self.execute([], request, readiness=lambda *args: (False, "login expired", Readiness(state="not_ready")))
        self.assertEqual(seen, [])
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertEqual(len(result["result"]["attempts"]), 1)
        self.assertEqual((result["result"]["outcome"] or {})["detail"], "login expired")

    def test_requested_and_actual_model_evidence_is_preserved(self):
        request = replace(self.request, requested="SoL", fallback=())
        directory, result, _ = self.execute([agent.Summary(rc=0, text="done", model=request.model)], request)
        row = self.registry.status(directory.name)
        for saved in (wire_session(result), wire_session(row), console.Data(self.registry).session(directory.name)):
            self.assertEqual(saved["actual_model"], request.model)
        self.assertEqual(row["launch"]["requested"], "SoL")
        self.assertEqual(row["launch"]["model"], request.model)
        self.assertIn(f"{request.model} (asked SoL)", describe(row))
        # Display vendor evidence if it differs; never relabel it as the requested model.
        self.assertIn("codex/vendor-reported (asked SoL)", describe(session_record(row, actual_model="vendor-reported")))

    def test_other_failures_and_model_prose_do_not_trigger_fallback(self):
        for summary, expected in [
            (agent.Summary(rc=1, vendor="invalid request"), "failed"),
            (agent.Summary(rc=0, text="rate limit exceeded"), "done"),
        ]:
            with self.subTest(summary=summary):
                _, result, seen = self.execute([summary])
                self.assertEqual(result["liveness"]["state"], expected)
                self.assertEqual(len(seen), 1)

    def test_resumed_request_stays_pinned_on_limit(self):
        request = replace(self.request, role="", fallback=(), resume="saved-ref")
        _, result, seen = self.execute([agent.Summary(rc=1, vendor="rate limit exceeded")], request)
        self.assertEqual(len(seen), 1)
        self.assertEqual((result["result"]["outcome"] or {})["reason"], "rate_limited")

    def test_empty_model_uses_native_default(self):
        request = replace(self.request, harness="opencode", model="", effort="", role="", fallback=())
        _, result, seen = self.execute([agent.Summary(rc=0)], request)
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertNotIn("-m", seen[0][0].argv)
        self.assertNotIn("--model", seen[0][0].argv)
        self.assertNotIn("--effort", seen[0][0].argv)
