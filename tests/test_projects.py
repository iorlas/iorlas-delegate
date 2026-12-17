"""Project routing policies use synthetic readiness and local model identities."""

import copy
import json
from dataclasses import replace
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from test_lanes import READY, LaneFixtures, object_at

from delegate import lanes, projects, routes, routing
from delegate.records import Record, Session
from delegate.registry import Registry, Request
from delegate.server import Server, run_request


class ProjectFixtures(LaneFixtures):
    def policy(self, roles: Record) -> None:
        object_at(self.projects, "projects")[str(self.base / "acme")] = {"roles": roles, "allow_training": True}
        self.write()

    def request(self, role: str = "think", model: str = "") -> Request:
        with patch("delegate.harnesses.Adapter.ready", return_value=READY):
            return run_request({"role": role, "model": model}, str(self.base / "acme"))


class ProjectParsing(ProjectFixtures):
    def test_strict_fields_lists_roles_and_references_do_not_echo_values(self):
        invalid: tuple[object, ...] = (
            None,
            list[object](),
            Record(),
            {"projects": list[object]()},
            {"projects": Record(), "extra": self.secret},
            {"projects": {"relative": Record()}},
            {"projects": {str(self.base / "acme/../beta"): Record()}},
            {"projects": {str(self.base): "acme"}},
        )
        bad_rules: tuple[object, ...] = (
            {"extra": self.secret},
            {"route": "missing"},
            {"route": ""},
            {"route": list[object]()},
            {"roles": list[object]()},
            {"roles": {"review": {"tier": ["sol"], "escalate": list[str]()}}},
            {"roles": {"think": {"tier": ["sol"]}}},
            {"roles": {"think": {"tier": list[str](), "escalate": list[str]()}}},
            {"roles": {"think": {"tier": ["sol", "sol"], "escalate": list[str]()}}},
            {"roles": {"think": {"tier": ["sol"], "escalate": ["sol"]}}},
            {"roles": {"think": {"tier": ["sol"], "escalate": ["opus", "opus"]}}},
            {"roles": {"think": {"tier": [self.secret], "escalate": list[str]()}}},
            {"roles": {"think": {"tier": ["sol"], "escalate": [self.secret]}}},
            {"roles": {"think": {"tier": [None], "escalate": list[str]()}}},
            {"roles": {"think": {"tier": "sol", "escalate": list[str]()}}},
            {"roles": {"think": {"tier": ["sol"], "escalate": list[str](), "extra": self.secret}}},
        )
        values = (*invalid, *({"projects": {str(self.base): rule}} for rule in bad_rules))
        path = self.config.with_name("projects.json")
        for value in values:
            path.write_text(json.dumps(value))
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "projects.json") as caught:
                projects.selection(str(self.base / "acme"))
            self.assertNotIn(self.secret, str(caught.exception))

    def test_duplicate_names_and_unreadable_files_fail_closed(self):
        path = self.config.with_name("projects.json")
        for text in (
            '{"projects":{},"projects":{}}',
            '{"projects":{"/a":{},"/a":{}}}',
            '{"projects":{"/a":{"roles":{"think":{"tier":[],"tier":[]}}}}}',
            '{"' + self.secret,
        ):
            path.write_text(text)
            with self.assertRaisesRegex(ValueError, "projects.json") as caught:
                projects.selection(str(self.base))
            self.assertNotIn(self.secret, str(caught.exception))
        path.unlink()
        path.symlink_to(self.base / "absent")
        with self.assertRaisesRegex(ValueError, "configuration is unreadable"):
            projects.selection(str(self.base))
        with (
            patch.object(lanes, "read_config", side_effect=ValueError("projects.json: configuration is unreadable")),
            self.assertRaisesRegex(ValueError, "unreadable"),
        ):
            projects.select(str(self.base), None)

    def test_old_lane_project_field_is_rejected_and_missing_rules_fail_closed(self):
        value = copy.deepcopy(self.value)
        value["projects"] = Record()
        with self.assertRaisesRegex(ValueError, "invalid fields"):
            lanes.parse(value)
        self.config.with_name("projects.json").unlink()
        with self.assertRaisesRegex(ValueError, "no project rule"):
            self.request()
        self.config.unlink()
        self.assertIsNone(projects.selection(str(self.base)))

    def test_route_requires_lane_config_even_outside_matching_project(self):
        self.config.unlink()
        with self.assertRaisesRegex(ValueError, "unknown route"):
            projects.selection(str(self.base / "unmatched"))

    def test_policy_only_machine_keeps_native_routing_outside_rules(self):
        self.projects = {"projects": {str(self.base / "acme"): Record()}}
        self.write()
        self.config.unlink()
        self.assertIsNone(projects.selection(str(self.base / "other")))
        with patch("delegate.harnesses.Adapter.ready", return_value=READY):
            request = run_request({"role": "think"}, str(self.base / "other"))
        self.assertEqual((request.harness, request.model), routing.CATALOG[routing.TIERS["high"][0]])


class ProjectRouting(ProjectFixtures):
    def test_tier_order_and_execution_fallback_exclude_escalation(self):
        self.policy({"think": {"tier": ["astra", "sol"], "escalate": ["opus"]}})
        request = self.request()
        self.assertEqual((request.harness, request.model), routing.CATALOG["astra"])
        self.assertEqual(request.fallback, (routing.CATALOG["sol"],))
        result = Session(identity={}, liveness={}, launch={}, usage={}, result={"outcome": {"reason": "rate_limited"}})
        retry = routes.retry(Registry(), request, result)
        if retry is None:
            self.fail("expected the second tier model")
        self.assertEqual((retry.harness, retry.model), routing.CATALOG["sol"])
        projects.admit(retry, routing.settings()[3])
        self.assertEqual(retry.fallback, ())
        self.assertIsNone(routes.retry(Registry(), retry, result))
        result["result"]["outcome"] = {"reason": "unavailable"}
        self.assertIsNotNone(routes.retry(Registry(), request, result))

    def test_unready_tier_does_not_try_ready_escalation_or_machine_defaults(self):
        self.policy({"think": {"tier": ["astra", "sol"], "escalate": ["opus"]}})
        with patch("delegate.routing.ready_model", side_effect=[(False, "absent", Readiness(state="not_ready")), READY]) as ready:
            selected = run_request({"role": "think"}, str(self.base / "acme"))
        self.assertEqual((selected.harness, selected.model), routing.CATALOG["sol"])
        self.assertEqual(ready.call_count, 2)
        with (
            patch("delegate.harnesses.Adapter.ready", return_value=(False, "absent", Readiness(state="not_ready"))) as ready,
            self.assertRaisesRegex(ValueError, "no ready model"),
        ):
            run_request({"role": "think"}, str(self.base / "acme"))
        self.assertEqual(ready.call_count, 2)

    def test_escalation_is_explicit_per_role_and_refusal_names_rule_role_alias(self):
        self.policy(
            {
                "think": {"tier": ["sonnet"], "escalate": ["opus"]},
                "build": {"tier": ["sol"], "escalate": []},
            }
        )
        self.assertEqual(self.request().model, routing.CATALOG["sonnet"][1])
        for selector in ("OPUS", routing.CATALOG["opus"][1], ":".join(routing.CATALOG["opus"])):
            request = self.request(model=selector)
            self.assertEqual(request.model, routing.CATALOG["opus"][1])
            self.assertEqual(request.fallback, ())
            projects.admit(request, routing.settings()[3])
        for role, alias in (("build", "opus"), ("think", "sol")):
            with self.assertRaises(ValueError) as caught:
                self.request(role, alias)
            self.assertEqual(str(caught.exception), f"project rule {self.base / 'acme'}: role {role} refuses model {alias}")
        scout = self.request("scout")
        self.assertEqual((scout.harness, scout.model), routing.CATALOG[routing.TIERS["low"][0]])
        self.assertEqual(self.request("scout", "opus").model, routing.CATALOG["opus"][1])

    def test_local_only_rule_with_provider_cap_and_lane_machine(self):
        alias = "local-fixture"
        pair = (routing.CATALOG["qwen"][0], "fixture/local")
        self.policy({role: {"tier": [alias], "escalate": []} for role in routing.ROLES})
        models = self.config.with_name("models.json")
        models.write_text(json.dumps({"providers": {"local-test": {"parallel": 1, "models": [alias]}}}))
        self.enterContext(patch.dict(routing.CATALOG, {alias: pair}))
        self.assertEqual(routing.settings()[2][pair], ("local-test", 1))
        for role in routing.ROLES:
            request = self.request(role)
            self.assertEqual((request.harness, request.model), pair)
            self.assertEqual((request.route, request.lane_name, request.fallback), ("", "", ()))
            projects.admit(request, routing.settings()[3])
            with self.assertRaisesRegex(ValueError, "refuses model"):
                self.request(role, "opus")
        local = str(self.base / "acme")
        self.projects = {"projects": {local: object_at(self.projects, "projects")[local]}}
        self.config.unlink()
        self.config.with_name("projects.json").write_text(json.dumps(self.projects))
        self.assertEqual(self.request().model, pair[1])

    def test_project_tiers_override_disabled_machine_tiers_and_explicit_only_aliases(self):
        self.policy({"think": {"tier": ["qwen"], "escalate": ["opus"]}})
        self.config.with_name("models.json").write_text(json.dumps({"tiers": {"high": []}}))
        self.assertEqual(self.request().model, routing.CATALOG["qwen"][1])
        self.assertEqual(self.request(model="opus").model, routing.CATALOG["opus"][1])

    def test_nested_rule_replaces_parent_roles_and_route(self):
        nested = self.base / "acme" / "nested"
        object_at(self.projects, "projects")[str(nested)] = {
            "roles": {"think": {"tier": ["sol"], "escalate": []}},
            "allow_training": True,
        }
        self.write()
        with patch("delegate.harnesses.Adapter.ready", return_value=READY):
            request = run_request({"role": "think"}, str(nested / "child"))
            scout = run_request({"role": "scout"}, str(nested))
        self.assertEqual((request.route, request.model), ("", routing.CATALOG["sol"][1]))
        self.assertEqual((scout.harness, scout.model), routing.CATALOG[routing.TIERS["low"][0]])
        self.assertEqual(self.request("scout").route, "acme")
        with self.assertRaisesRegex(ValueError, "no project rule"):
            run_request({"role": "think"}, str(self.base / "acme-other"))

    def test_lane_boundary_still_applies_to_explicit_escalation(self):
        object_at(self.projects, "projects", str(self.base / "acme"))["roles"] = {"think": {"tier": ["sonnet"], "escalate": ["sol"]}}
        self.write()
        self.assertEqual(self.request().lane_name, "acme")
        with self.assertRaisesRegex(ValueError, "lane boundary"):
            self.request(model="sol")

    def test_route_steps_keep_project_order_and_never_choose_escalation(self):
        rule = object_at(self.projects, "projects", str(self.base / "acme"))
        rule["roles"] = {"think": {"tier": ["sonnet", "haiku"], "escalate": ["opus"]}}
        object_at(self.value, "routes", "acme")["steps"] = [
            {"lane": "acme", "until": {"window_exhausted": True}},
            {"lane": "personal"},
        ]
        self.write()
        request = self.request()
        self.assertEqual((request.lane_name, request.model), ("acme", routing.CATALOG["sonnet"][1]))
        with patch("delegate.harnesses.Adapter.ready", return_value=READY):
            next_step, _reason = routes.choose(Registry(), request, after="acme")
        self.assertEqual((next_step.lane_name, next_step.model), ("personal", routing.CATALOG["sonnet"][1]))
        projects.admit(next_step, routing.settings()[3])
        self.assertEqual(self.request(model="opus").model, routing.CATALOG["opus"][1])

    def test_resume_allows_saved_model_moved_to_escalation_but_new_role_only_does_not(self):
        self.policy({"think": {"tier": ["sonnet"], "escalate": []}})
        request = self.request()
        self.policy({"think": {"tier": ["sol"], "escalate": ["sonnet"]}})
        self.assertIsNone(projects.admit(replace(request, resume="saved"), routing.settings()[3]))
        with self.assertRaisesRegex(ValueError, "refuses model sonnet"):
            projects.admit(request, routing.settings()[3])
        self.assertEqual(self.request().model, routing.CATALOG["sol"][1])

    def test_resume_keeps_binding_and_revalidates_saved_model_without_rerouting(self):
        self.policy({"think": {"tier": ["sonnet"], "escalate": ["opus"]}})
        request = self.request(model="opus")
        brief = self.base / "brief.txt"
        brief.write_text("Synthetic task")
        server = Server()
        directory = server.registry.create(replace(request, brief=str(brief)))
        row = server.registry.status(directory.name)
        row["liveness"]["state"] = "done"
        row["result"]["vendor_ref"] = vendor_ref = "saved"
        with (
            patch.object(server, "launch", return_value="resumed") as launch,
            patch("delegate.routing.select", side_effect=RuntimeError("must retain model")),
            patch("delegate.server.observation", return_value="gone"),
        ):
            self.assertEqual(server.resume({"session": directory.name}, [row]), ("resumed", "Resumed"))
        resumed = launch.call_args.args[0]
        self.assertEqual((resumed.harness, resumed.model, resumed.lane_name), (request.harness, request.model, ""))
        self.assertEqual((resumed.resume, resumed.fallback), (vendor_ref, ()))
        self.policy({"think": {"tier": ["sonnet"], "escalate": []}})
        with patch.object(server, "launch") as launch, self.assertRaisesRegex(ValueError, "role think refuses model opus"):
            server.resume({"session": directory.name}, [row])
        launch.assert_not_called()
        with self.assertRaisesRegex(ValueError, "refuses model opus"):
            projects.admit(resumed, routing.settings()[3])
