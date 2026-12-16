"""Ordered admission uses the existing spend ledger and machine-wide reservation lock."""

import copy
import json
import os
import subprocess
import sys
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import override
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from hermetic import HANG_CAP, frozen_time
from sessions import session_record
from test_licenses import READY, LicenseFixtures, object_at

from delegate import lanes, ledger, licenses, limits, projects, routing, worker
from delegate.process import invoke
from delegate.records import Record, Session
from delegate.registry import Registry, Request
from delegate.server import run_request
from delegate.worker import agent


class StepFixtures(LicenseFixtures):
    @override
    def setUp(self):
        super().setUp()
        self.clock = frozen_time(datetime(2026, 12, 16, tzinfo=UTC).timestamp())
        context = patch("delegate.ledger.time.time", self.clock.clock)
        context.start()
        self.addCleanup(context.stop)
        object_at(self.value, "licenses", "acme")["period"] = {"monthly": 1}
        object_at(self.value, "sets", "acme")["steps"] = [
            {"license": "acme", "until": {"spent_usd": 150}},
            {"license": "personal"},
        ]
        self.write()
        self.registry = Registry()
        self.brief = self.base / "brief.txt"
        self.brief.write_text("Return synthetic facts")

    def request(self, selector: str = "") -> Request:
        with patch("delegate.harnesses.Adapter.ready", return_value=READY):
            return replace(run_request({"role": "scout", "model": selector}, str(self.base / "acme")), brief=str(self.brief))

    def fact(self, amount: float, **fields: object) -> tuple[Path, Session]:
        request = Request(
            "claude",
            routing.CATALOG["sonnet"][1],
            "",
            str(self.base / "acme"),
            str(self.brief),
            role="scout",
            license_set="acme",
            license_name="acme",
            license_kind="api_key",
            api_key_env="ACME_AUTH",
        )
        directory = self.registry.create(request)
        row = session_record(
            self.registry.read(directory, "state.json"),
            admitted_at=self.clock.clock(),
            ended_at=self.clock.clock(),
            reserved_usd=0,
            cost_usd=amount,
            cost_source="harness",
            state="failed",
            **fields,
        )
        self.registry.put(directory, "attempt-" + row["liveness"]["attempt_id"] + ".json", row)
        return directory, row

    def execute(self, request: Request, summaries: list[agent.Summary]) -> tuple[Path, Session, list[agent.LaunchSpec]]:
        directory = self.registry.create(request)
        specs: list[agent.LaunchSpec] = []

        def run(_harness: agent.Harness, spec: agent.LaunchSpec, *_args: object, **_kwargs: object) -> agent.RunOutcome:
            specs.append(spec)
            summary = summaries.pop(0)
            return agent.RunOutcome(rc=summary.rc, summary=summary)

        with (
            patch("delegate.harnesses.Adapter.ready", return_value=READY),
            patch("delegate.worker.agent.run", side_effect=run),
            patch("delegate.worker.git.snapshot", return_value={"unavailable": "fixture"}),
        ):
            worker.execute(directory)
        return directory, self.registry.read(directory, "result.json"), specs


class StepParsing(StepFixtures):
    def test_valid_spend_and_window_steps(self):
        config = licenses.parse(self.value)
        self.assertEqual([step.license for step in config.sets["acme"]], ["acme", "personal"])
        object_at(self.value, "sets", "acme", "steps", 0)["until"] = {"window_exhausted": True}
        object_at(self.value, "sets", "acme", "steps", 1)["until"] = {"window_exhausted": True}
        self.assertTrue(licenses.parse(self.value).sets["acme"][1].window_exhausted)

    def test_invalid_steps_and_conditions(self):
        variants = (
            [{"license": "acme"}, {"license": "personal"}],
            [{"license": "acme", "until": {"spent_usd": 1}}],
            [{"license": "personal", "until": {"spent_usd": 1}}, {"license": "acme"}],
            [{"license": "acme", "until": {"window_exhausted": False}}, {"license": "personal"}],
            [{"license": "acme", "until": {"spent_usd": 1, "window_exhausted": True}}, {"license": "personal"}],
            [{"license": "acme", "until": {"credit_exhausted": True}}, {"license": "personal"}],
            [{"license": "acme", "until": Record()}, {"license": "personal"}],
            [{"license": "acme", "until": {"spent_usd": 1}}, {"license": "acme"}],
            [{"license": "unknown"}],
            [{"license": "acme", "other": True}],
        )
        for steps in variants:
            with self.subTest(steps=steps):
                value = copy.deepcopy(self.value)
                object_at(value, "sets", "acme")["steps"] = steps
                with self.assertRaises(ValueError):
                    licenses.parse(value)
        del object_at(self.value, "licenses", "acme")["period"]
        with self.assertRaisesRegex(ValueError, "period"):
            licenses.parse(self.value)

    def test_two_consumer_subscriptions_are_rejected(self):
        object_at(self.value, "licenses")["other"] = {"harness": "claude", "kind": "subscription"}
        object_at(self.value, "sets", "acme")["steps"] = [
            {"license": "personal", "until": {"window_exhausted": True}},
            {"license": "other"},
        ]
        with self.assertRaisesRegex(ValueError, "multiple subscription"):
            licenses.parse(self.value)


class StepAdmission(StepFixtures):
    def test_threshold_just_below_and_at_and_monthly_reset(self):
        self.fact(149.99)
        self.assertEqual(self.request().license_name, "acme")
        self.fact(0.01)
        self.assertEqual(self.request().license_name, "personal")
        self.clock.advance(31 * 86400)
        self.assertEqual(self.request().license_name, "acme")

    def test_reserves_switch_the_second_admission_and_cancellation_restores_first(self):
        self.fact(149)
        first, second = self.request(), self.request()
        one, two = self.registry.create(first), self.registry.create(second)
        with closing(limits.Slots(self.registry, one)) as slots:
            self.assertTrue(slots.acquire(self.registry.request(one)))
        with patch("delegate.harnesses.Adapter.ready", return_value=READY), closing(limits.Slots(self.registry, two)) as slots:
            self.assertTrue(slots.acquire(self.registry.request(two)))
            self.assertEqual((slots.request or second).license_name, "personal")
        self.assertNotIn("reserved_usd", self.registry.read(two, "state.json")["liveness"])
        row = session_record(self.registry.read(one, "state.json"), cost_usd=0, cost_source="harness", state="stopped")
        ledger.settle(self.registry, one, row)
        self.assertEqual(self.request().license_name, "acme")

    def test_absolute_ceiling_applies_before_step_threshold_and_records_transition(self):
        object_at(self.value, "licenses", "acme")["budget_usd"] = 10
        self.write()
        request = self.request()
        self.fact(10)
        directory, result, specs = self.execute(request, [agent.Summary(rc=0, text="done", cost=0)])
        self.assertEqual(len(specs), 1)
        attempt = result["result"]["attempts"][0]
        self.assertEqual(attempt["launch"]["license_name"], "personal")
        self.assertEqual((attempt["result"]["outcome"] or {})["evidence"]["transition"], "spent_usd")
        self.assertEqual(self.registry.request(directory).license_name, "personal")

    def test_readiness_and_missing_login_do_not_switch_payment_method(self):
        for pinned in (True, False):
            object_at(self.value, "sets", "acme")["pinned"] = pinned
            self.write()
            with (
                patch("delegate.harnesses.Adapter.ready", return_value=(False, self.secret, Readiness(state="not_ready"))),
                self.assertRaises(ValueError) as caught,
            ):
                run_request({"role": "scout"}, str(self.base / "acme"))
            self.assertIn("license set acme (acme, personal)", str(caught.exception))
            self.assertNotIn(self.secret, str(caught.exception))
        with patch.dict(os.environ):
            os.environ.pop("ACME_AUTH")
            with self.assertRaisesRegex(ValueError, "ACME_AUTH"):
                run_request({"role": "scout"}, str(self.base / "acme"))

    def test_simultaneous_admissions_serialize_the_threshold_with_reserves(self):
        object_at(self.value, "sets", "acme", "steps", 0)["until"] = {"spent_usd": 2}
        self.write()
        runs = [self.registry.create(self.request()) for _ in range(2)]
        code = (
            "import sys; from pathlib import Path; from unittest.mock import patch; "
            "from any_agent.readiness import Readiness; from delegate.registry import Registry; "
            "from delegate.limits import Slots; from delegate import ledger; "
            "ledger.time.time=lambda: float(sys.argv[2]); r=Registry(); d=Path(sys.argv[1]); "
            "sys.stdin.read(1); s=Slots(r,d); "
            "p=patch('delegate.harnesses.Adapter.ready',return_value=(True,'',Readiness(state='ready',executable='/fake/cli'))); "
            "p.start(); ok=s.acquire(r.request(d)); "
            "print(r.request(d).license_name if ok else s.error,flush=True); s.close()"
        )
        procs = [
            invoke(
                subprocess.Popen,
                [sys.executable, "-c", code, str(directory), str(self.clock.clock())],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src")),
            )
            for directory in runs
        ]
        for proc in procs:
            self.addCleanup(proc.kill if proc.poll() is None else lambda: None)
            if proc.stdin is None:
                self.fail("missing subprocess admission gate")
            proc.stdin.write("x")
            proc.stdin.flush()
        outputs = [proc.communicate(timeout=HANG_CAP) for proc in procs]
        self.assertEqual([proc.returncode for proc in procs], [0, 0], outputs)
        self.assertEqual(sorted(out.strip() for out, _err in outputs), ["acme", "personal"])

    def test_resume_keeps_original_license_when_first_step_stops(self):
        request = replace(self.request(), resume="saved", fallback=())
        self.fact(150)
        _directory, result, specs = self.execute(request, [])
        self.assertEqual(specs, [])
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertIn("license set acme (acme, personal)", json.dumps(result))

    def test_no_step_admits_names_set_and_licenses(self):
        self.fact(150)
        _directory, row = self.fact(0, license_name="personal", license_kind="subscription")
        row["result"]["outcome"] = {
            "exhaustion": "window_exhausted",
            "evidence": {
                "rate_limits": [{"exhausted": True, "resets_at": self.clock.clock() + 100}],
            },
        }
        self.registry.put(_directory, "attempt-" + row["liveness"]["attempt_id"] + ".json", row)
        with self.assertRaisesRegex(ValueError, "license set acme \\(acme, personal\\).*window_exhausted"):
            self.request()

    def test_final_license_ceiling_has_visible_failure(self):
        object_at(self.value, "sets", "acme")["steps"] = [{"license": "acme"}]
        object_at(self.value, "licenses", "acme")["budget_usd"] = 1
        self.write()
        self.fact(1)
        with self.assertRaisesRegex(ValueError, "license set acme \\(acme\\).*spent_usd"):
            self.request()

    def test_binding_check_keeps_every_step_exclusive(self):
        request = self.request()
        with self.assertRaisesRegex(ValueError, "binding changed"):
            projects.admit(replace(request, license_name="beta", api_key_env="BETA_AUTH"))
        config = licenses.load()
        if config is None:
            self.fail("missing license configuration")
        selected, _reason = lanes.choose(self.registry, request)
        self.assertIn(selected.license_name, [step.license for step in config.sets["acme"]])
