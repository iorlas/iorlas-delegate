"""Training facts and project consent use synthetic harnesses and readiness only."""

import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from typing import override
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from app_dirs import config_dir

from delegate import catalog, harnesses, lanes, projects, routes, routing, worker
from delegate.records import Record, Session
from delegate.registry import Registry, Request
from delegate.server import Server, run_request

PAIRS = {
    "public-model": ("public", "fixture/public"),
    "opaque-model": ("opaque", "fixture/opaque"),
    "local-model": ("local", "fixture/local"),
    "backup-model": ("backup", "fixture/backup"),
}
READY = (True, "", Readiness(state="ready", executable="/synthetic/worker"))


class Training(unittest.TestCase):
    @override
    def setUp(self) -> None:
        self.base = Path.home().resolve()
        self.enterContext(patch.dict(os.environ, DELEGATE_DATA_DIR=str(self.base / "data")))
        self.config = config_dir("delegate")
        self.config.mkdir(parents=True, exist_ok=True)
        self.rule: Record = {}
        adapter = next(iter(harnesses.ADAPTERS.values()))
        self.enterContext(patch.dict(harnesses.ADAPTERS, dict.fromkeys((pair[0] for pair in PAIRS.values()), adapter), clear=True))
        self.enterContext(patch.dict(catalog.CATALOG, PAIRS, clear=True))
        self.enterContext(patch.dict(routing.EXPLICIT_TIERS, dict[str, str](), clear=True))
        self.enterContext(patch.dict(catalog.TRAINING, {"public": "yes", "local": "no", "backup": "no"}, clear=True))
        self.enterContext(patch.dict(catalog.LANE_KINDS, {"opaque": ("subscription",)}, clear=True))
        self.enterContext(patch.dict(routing.TIERS, {tier: list(PAIRS) for tier in ("low", "mid", "high")}, clear=True))
        self.write_rule()

    def write_rule(self) -> None:
        (self.config / "projects.json").write_text(json.dumps({"projects": {str(self.base): self.rule}}))

    def models(self, value: object) -> None:
        (self.config / "models.json").write_text(json.dumps(value))

    def request(self, selector: str = "") -> Request:
        return run_request({"role": "think", "model": selector}, str(self.base))

    def bind(self, fact: str) -> None:
        value = {
            "lanes": {"client": {"harness": "opaque", "kind": "subscription", "training": fact}},
            "routes": {"client": {"steps": [{"lane": "client"}]}},
        }
        (self.config / "lanes.json").write_text(json.dumps(value))
        self.rule["route"] = "client"
        self.write_rule()

    def test_lane_field_defaults_and_rejects_invalid_values(self) -> None:
        spec: Record = {"harness": "opaque", "kind": "subscription"}
        self.assertEqual(lanes.lane_spec("client", spec).training, "unknown")
        for fact in ("no", "yes", "unknown"):
            self.assertEqual(lanes.lane_spec("client", dict(spec, training=fact)).training, fact)
        for raw in (None, True, 1, "NO", "invalid", list[object](), Record()):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "training must be no, yes or unknown"):
                lanes.lane_spec("client", dict(spec, training=raw))

    def test_machine_override_parsing_and_validation(self) -> None:
        overrides = {"public": "no", "opaque": "yes", "local": "unknown"}
        self.models({"training": overrides})
        self.assertEqual(routing.settings()[3], overrides)
        for value, error in (
            ({"training": list[object]()}, "a training object"),
            ({"training": {"absent": "no"}}, "unknown training harness: absent"),
            ({"training": {"opaque": True}}, "training must be no, yes or unknown: opaque"),
            ({"training": {"opaque": "invalid"}}, "training must be no, yes or unknown: opaque"),
        ):
            self.models(value)
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, error):
                routing.settings()

    def test_resolver_precedence_and_unknown_default(self) -> None:
        empty: dict[str, str] = {}
        self.assertEqual(projects.training("public", None, empty), "yes")
        self.assertEqual(projects.training("local", None, empty), "no")
        self.assertEqual(projects.training("opaque", None, empty), "unknown")
        self.assertEqual(projects.training("public", None, {"public": "no"}), "no")
        self.assertEqual(projects.training("local", None, {"local": "unknown"}), "unknown")
        lane = lanes.Lane("client", "opaque", "subscription", training="yes")
        self.assertEqual(projects.training("opaque", lane, {"opaque": "no"}), "yes")
        self.assertEqual(projects.training("opaque", replace(lane, training="no"), {"opaque": "yes"}), "no")
        self.assertEqual(projects.training("opaque", replace(lane, training="unknown"), {"opaque": "no"}), "unknown")

    def test_default_consent_refuses_may_train_and_allows_declared_no(self) -> None:
        rule = projects.select(str(self.base), None)
        self.assertIsNotNone(rule)
        for alias, fact in (("public-model", "yes"), ("opaque-model", "unknown")):
            with self.subTest(alias=alias), self.assertRaises(ValueError) as caught:
                projects.check(rule, "think", PAIRS[alias], True, None, dict[str, str]())
            message = str(caught.exception)
            for part in (str(self.base), "role think", alias, PAIRS[alias][0], f"training {fact}", '"training": "no"', "allow_training"):
                self.assertIn(part, message)
        projects.check(rule, "think", PAIRS["local-model"], True, None, dict[str, str]())
        projects.check(rule, "think", PAIRS["opaque-model"], True, None, {"opaque": "no"})

    def test_rule_consent_requires_a_boolean(self) -> None:
        for raw in (None, 0, 1, "true", list[object](), Record()):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "allow_training must be boolean"):
                projects.parse({"projects": {str(self.base): {"allow_training": raw}}}, None)

    def test_consent_true_and_unmatched_projects_preserve_native_routing(self) -> None:
        self.rule["allow_training"] = True
        self.write_rule()
        with patch.object(routing, "ready_model", return_value=READY):
            self.assertEqual(self.request().harness, "public")
            self.assertEqual(self.request("opaque-model").harness, "opaque")
        self.rule.clear()
        (self.config / "projects.json").write_text(json.dumps({"projects": {str(self.base / "elsewhere"): self.rule}}))
        with patch.object(routing, "ready_model", return_value=READY):
            request = self.request("public-model")
        self.assertIsNone(projects.admit(request, routing.settings()[3]))

    def test_role_only_skips_refused_models_without_probing_them(self) -> None:
        with patch.object(routing, "ready_model", return_value=READY) as ready:
            request = self.request()
        self.assertEqual((request.harness, request.model), PAIRS["local-model"])
        self.assertEqual(request.fallback, (PAIRS["backup-model"],))
        self.assertEqual([call.args[0] for call in ready.call_args_list], [PAIRS["local-model"], PAIRS["backup-model"]])
        result = Session(identity={}, launch={}, liveness={}, usage={}, result={"outcome": {"reason": "rate_limited"}})
        retry = routes.retry(Registry(), request, result)
        if retry is None:
            self.fail("expected the consented fallback")
        self.assertEqual((retry.harness, retry.model), PAIRS["backup-model"])
        self.assertIsNone(projects.admit(retry, routing.settings()[3]))

    def test_all_refused_and_explicit_model_fail_visibly_before_launch(self) -> None:
        self.models({"tiers": {"high": ["public-model", "opaque-model"]}})
        server = Server()
        with (
            patch.object(routing, "ready_model") as ready,
            self.assertRaisesRegex(ValueError, "training yes.*training unknown"),
        ):
            self.request()
        ready.assert_not_called()
        with (
            patch.object(routing, "ready_model") as ready,
            patch.object(server, "launch") as launch,
            self.assertRaisesRegex(ValueError, "role think: public-model.*training yes"),
        ):
            server.run({"role": "think", "model": "public-model", "brief": "synthetic task", "cwd": str(self.base)}, [])
        ready.assert_not_called()
        launch.assert_not_called()
        self.assertEqual(server.registry.list_all(), [])

    def test_machine_override_changes_routing_and_uncataloged_explicit_admission(self) -> None:
        self.models({"training": {"public": "no", "opaque": "no"}})
        with patch.object(routing, "ready_model", return_value=READY):
            request = self.request()
            custom = self.request("opaque:fixture/custom")
        self.assertEqual(request.harness, "public")
        self.assertIsNone(projects.admit(custom, routing.settings()[3]))
        self.models({"training": {"opaque": "unknown"}})
        with self.assertRaisesRegex(ValueError, "opaque:fixture/custom.*training unknown"):
            projects.admit(custom, routing.settings()[3])

    def test_lane_fact_wins_and_launch_rechecks_changes(self) -> None:
        self.bind("no")
        self.models({"training": {"opaque": "yes"}})
        with patch.object(routing, "ready_model", return_value=READY):
            request = self.request()
        lane = projects.admit(request, routing.settings()[3])
        self.assertIsNotNone(lane)
        self.assertEqual(request.lane_name, "client")
        self.bind("unknown")
        with (
            patch.object(worker, "Registry") as registry,
            self.assertRaisesRegex(ValueError, "opaque-model.*training unknown"),
        ):
            worker.spawn(request)
        registry.assert_not_called()
        with patch.object(routing, "ready_model") as ready, self.assertRaisesRegex(ValueError, "training unknown"):
            self.request()
        ready.assert_not_called()

    def test_fallback_skips_newly_refused_candidates_and_reports_exhaustion(self) -> None:
        self.rule["allow_training"] = True
        self.write_rule()
        with patch.object(routing, "ready_model", return_value=READY):
            request = self.request()
        self.rule.clear()
        self.write_rule()
        result = Session(identity={}, launch={}, liveness={}, usage={}, result={"outcome": {"reason": "unavailable"}})
        retry = routes.retry(Registry(), request, result)
        if retry is None:
            self.fail("expected fallback past a newly refused candidate")
        self.assertEqual((retry.harness, retry.model), PAIRS["local-model"])
        self.models({"training": {"local": "yes", "backup": "unknown"}})
        with self.assertRaisesRegex(ValueError, "no admissible fallback.*training unknown.*training yes.*training unknown"):
            routes.retry(Registry(), request, result)

    def test_resume_pins_model_and_lane_and_rechecks_consent(self) -> None:
        for bound in (False, True):
            if bound:
                self.bind("no")
            self.rule["allow_training"] = True
            self.write_rule()
            with patch.object(routing, "ready_model", return_value=READY):
                request = self.request("opaque-model")
            brief = self.base / "brief.txt"
            brief.write_text("synthetic task")
            server = Server()
            directory = server.registry.create(replace(request, brief=str(brief)))
            row = server.registry.status(directory.name)
            row["liveness"]["state"] = "done"
            row["result"]["vendor_ref"] = "synthetic-ref"
            with (
                patch.object(server, "launch", return_value="resumed") as launch,
                patch("delegate.server.observation", return_value="gone"),
                patch.object(routing, "select", side_effect=RuntimeError("must retain original binding")),
            ):
                self.assertEqual(server.resume({"session": directory.name}, [row]), ("resumed", "Resumed"))
            resumed = launch.call_args.args[0]
            self.assertEqual((resumed.harness, resumed.model, resumed.lane_name), (request.harness, request.model, request.lane_name))
            self.rule["allow_training"] = False
            self.write_rule()
            if bound:
                self.bind("unknown")
            with (
                patch.object(server, "launch") as launch,
                self.assertRaisesRegex(ValueError, "opaque-model.*training unknown"),
            ):
                server.resume({"session": directory.name}, [row])
            launch.assert_not_called()
            with self.assertRaisesRegex(ValueError, "training unknown"):
                projects.admit(resumed, routing.settings()[3])
