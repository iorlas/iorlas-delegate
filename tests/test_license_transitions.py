"""Only shelf's typed exhaustion may retry an execution on the next license step."""

import json
from dataclasses import replace
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.quota import RateLimit
from any_agent.readiness import Readiness
from test_license_steps import StepFixtures
from test_licenses import READY, object_at

from delegate import lanes, routing, worker
from delegate.worker import agent


class StepTransitions(StepFixtures):
    def window(self, reset: float | None = None) -> agent.Summary:
        return agent.Summary(
            rc=1,
            vendor="rate_limit_exceeded",
            cost=0,
            rate_limits=(RateLimit(window="five_hour", exhausted=True, resets_at=reset),),
        )

    def test_window_exhaustion_retries_same_session_and_persists_evidence(self):
        for reset in (None, self.clock.clock() + 100):
            with self.subTest(reset=reset):
                request = self.request()
                directory, result, specs = self.execute(request, [self.window(reset), agent.Summary(rc=0, text="answer", cost=0)])
                self.assertEqual(result["liveness"]["state"], "done", result)
                self.assertEqual(len(specs), 2)
                attempts = result["result"]["attempts"]
                self.assertEqual([a["launch"]["license_name"] for a in attempts], ["acme", "personal"])
                self.assertEqual(len({a["liveness"]["attempt_id"] for a in attempts}), 2)
                self.assertEqual({a["identity"]["session_id"] for a in attempts}, {directory.name})
                outcome = attempts[0]["result"]["outcome"] or {}
                self.assertEqual(outcome["exhaustion"], "window_exhausted")
                self.assertEqual(outcome["evidence"]["transition"], "window_exhausted")
                for row in attempts:
                    saved = self.registry.read(directory, "attempt-" + row["liveness"]["attempt_id"] + ".json")
                    self.assertEqual(saved, row)
                with patch("delegate.harnesses.Adapter.ready", return_value=READY):
                    selected, _reason = lanes.choose(self.registry, request, directory.name)
                self.assertEqual(selected.license_name, "personal")
                if reset is None:
                    self.assertEqual(self.request().license_name, "acme")
                else:
                    self.assertEqual(self.request().license_name, "personal")
                    self.clock.advance(101)
                    self.assertEqual(self.request().license_name, "acme")

    def test_credit_exhaustion_retries_and_period_reset_reenables_first_step(self):
        directory, result, specs = self.execute(
            self.request(),
            [agent.Summary(rc=1, vendor="Credit balance is too low", cost=0), agent.Summary(rc=0, text="done", cost=0)],
        )
        self.assertEqual(len(specs), 2)
        first = result["result"]["attempts"][0]
        self.assertEqual((first["result"]["outcome"] or {})["exhaustion"], "credit_exhausted")
        self.assertEqual((first["result"]["outcome"] or {})["evidence"]["transition"], "credit_exhausted")
        self.assertEqual(self.registry.request(directory).license_name, "personal")
        self.assertEqual(self.request().license_name, "personal")
        self.clock.advance(31 * 86400)
        self.assertEqual(self.request().license_name, "acme")

    def test_manual_period_reset_clears_credit_exhaustion(self):
        self.execute(
            self.request(),
            [agent.Summary(rc=1, vendor="Credit balance is too low", cost=0), agent.Summary(rc=0, text="done", cost=0)],
        )
        self.assertEqual(self.request().license_name, "personal")
        object_at(self.value, "licenses", "acme")["period"] = {"since": "2026-12-17T00:00:00Z"}
        self.write()
        self.clock.advance(86400)
        self.assertEqual(self.request().license_name, "acme")

    def test_credit_without_period_is_suppressed_only_within_session(self):
        del object_at(self.value, "licenses", "acme")["period"]
        object_at(self.value, "sets", "acme", "steps", 0)["until"] = {"window_exhausted": True}
        self.write()
        request = self.request()
        directory, result, specs = self.execute(
            request,
            [agent.Summary(rc=1, vendor="Credit balance is too low", cost=0), agent.Summary(rc=0, text="done", cost=0)],
        )
        self.assertEqual(len(specs), 2, result)
        with patch("delegate.harnesses.Adapter.ready", return_value=READY):
            self.assertEqual(lanes.choose(self.registry, request, directory.name)[0].license_name, "personal")
        self.assertEqual(self.request().license_name, "acme")

    def test_generic_429_login_and_transient_errors_do_not_advance(self):
        for summary in (
            agent.Summary(rc=1, vendor="Too many requests", facts={"http_status": 429}, cost=0),
            agent.Summary(rc=1, vendor="login failed", facts={"http_status": 401}, cost=0),
            agent.Summary(rc=1, vendor="temporary network failure", cost=0),
        ):
            with self.subTest(summary=summary):
                _directory, result, specs = self.execute(self.request(), [summary])
                self.assertEqual(len(specs), 1)
                self.assertEqual(result["liveness"]["state"], "failed")
                self.assertNotIn("exhaustion", result["result"]["outcome"] or {})
                self.assertNotIn("evidence", result["result"]["outcome"] or {})
                self.assertEqual(self.request().license_name, "acme")

    def test_newly_unready_launch_does_not_retry(self):
        request = self.request()
        directory = self.registry.create(request)
        with (
            patch("delegate.harnesses.Adapter.ready", return_value=(False, "login", Readiness(state="not_ready"))),
            patch("delegate.worker.agent.run") as run,
            patch("delegate.worker.git.snapshot", return_value={"unavailable": "fixture"}),
        ):
            worker.execute(directory)
        run.assert_not_called()
        result = self.registry.read(directory, "result.json")
        self.assertEqual(len(result["result"]["attempts"]), 1)
        self.assertEqual(result["launch"]["license_name"], "acme")

    def test_explicit_model_and_resume_have_single_attempt_semantics(self):
        for request in (self.request("sonnet"), replace(self.request(), resume="saved", fallback=())):
            with self.subTest(request=request):
                _directory, result, specs = self.execute(request, [self.window()])
                self.assertEqual(len(specs), 1)
                self.assertEqual(len(result["result"]["attempts"]), 1)
                self.assertEqual(result["liveness"]["state"], "failed")

    def test_exhausted_final_step_names_entire_set_and_never_leaves_it(self):
        request = replace(self.request(), fallback=(routing.CATALOG["sol"],))
        directory, result, specs = self.execute(request, [self.window(), self.window()])
        self.assertEqual(len(specs), 2)
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertIn("license set acme (acme, personal)", json.dumps(result))
        self.assertEqual(self.registry.request(directory).license_name, "personal")
        self.assertEqual([a["launch"]["license_name"] for a in result["result"]["attempts"]], ["acme", "personal"])

    def test_each_step_is_attempted_once_with_identical_attempt_timestamps(self):
        object_at(self.value, "sets", "acme")["steps"] = [
            {"license": "acme", "until": {"window_exhausted": True}},
            {"license": "beta", "until": {"window_exhausted": True}},
            {"license": "personal"},
        ]
        self.write()
        _directory, result, specs = self.execute(
            self.request(),
            [self.window(), self.window(), agent.Summary(rc=0, text="answer", cost=0)],
        )
        self.assertEqual(len(specs), 3)
        attempts = result["result"]["attempts"]
        self.assertEqual([row["launch"]["license_name"] for row in attempts], ["acme", "beta", "personal"])
        self.assertEqual(len({row["liveness"]["ended_at"] for row in attempts}), 1)

    def test_unknown_cost_prevents_switch_even_with_typed_exhaustion(self):
        _directory, result, specs = self.execute(self.request(), [replace(self.window(), cost=None)])
        self.assertEqual(len(specs), 1)
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertIn("cost unknown", json.dumps(result))

    def test_synthetic_secrets_are_absent_from_all_persisted_artifacts(self):
        request = self.request()
        directory, result, specs = self.execute(
            request,
            [self.window(), agent.Summary(rc=0, text="answer " + self.secret, cost=0)],
        )
        self.assertEqual(len(specs), 2)
        self.assertNotIn(self.secret, json.dumps(result))
        self.assertIn("[REDACTED]", json.dumps(result))
        for path in directory.rglob("*"):
            if path.is_file():
                self.assertNotIn(self.secret.encode(), path.read_bytes(), path.name)
