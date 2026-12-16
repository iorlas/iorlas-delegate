"""Exclusive project licenses; all credentials and harness responses are synthetic."""

import copy
import json
import os
import subprocess
import unittest
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import cast, override
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401
from any_agent.events import Msg
from any_agent.readiness import Readiness
from app_dirs import config_dir
from sessions import session_record

from delegate import git, harnesses, licenses, policy, projects, quota, routing, worker
from delegate.activity import ActivitySink
from delegate.environment import worker_env
from delegate.records import Record, Session
from delegate.registry import Registry, Request
from delegate.server import Server, run_request

NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}
READY = (True, "", Readiness(state="ready", executable="/fake/claude"))


def object_at(value: Record, *keys: str | int) -> Record:
    item: object = value
    for key in keys:
        item = cast(Record, item)[key] if isinstance(key, str) else cast(list[object], item)[key]
    return cast(Record, item)


class LicenseFixtures(unittest.TestCase):
    @override
    def setUp(self):
        self.base = Path.home().resolve()
        self.config = config_dir("delegate") / "licenses.json"
        self.config.parent.mkdir(parents=True, exist_ok=True)
        self.value: Record = {
            "licenses": {
                **{
                    name: {"harness": "claude", "kind": "api_key", "credential": {"env": name.upper() + "_AUTH"}}
                    for name in ("acme", "beta", "gamma")
                },
                "personal": {"harness": "claude", "kind": "subscription"},
            },
            "sets": {name: {"pinned": True, "steps": [{"license": name}]} for name in ("acme", "beta", "gamma", "personal")},
        }
        self.projects: Record = {"projects": {str(self.base / name): {"set": name} for name in ("acme", "beta", "gamma", "personal")}}
        for name in object_at(self.value, "sets"):
            (self.base / name).mkdir()
        self.write()
        self.secret = "synthetic-acme-private-credential-" + str(123456789)
        self.env = {
            "ACME_AUTH": self.secret,
            "BETA_AUTH": "synthetic-beta-private-credential-0123456789",
            "GAMMA_AUTH": "synthetic-gamma-private-credential-0123456789",
            "DELEGATE_DATA_DIR": str(self.base / "data"),
            "DELEGATE_PARENT_ID": "test",
        }
        for target, values in ((os.environ, self.env), (licenses.__dict__, {"_secrets": set[str]()})):
            context = patch.dict(target, values)
            context.start()
            self.addCleanup(context.stop)

    def write(self, value: object = None) -> None:
        self.config.write_text(json.dumps(self.value if value is None else value))
        self.config.with_name("projects.json").write_text(json.dumps(self.projects))

    def binding(self, path: Path) -> tuple[str, licenses.License]:
        selected = projects.selection(str(path))
        if selected is None:
            self.fail("expected a configured license binding")
        return selected


class Parsing(LicenseFixtures):
    def test_three_clients_and_personal_use_canonical_longest_component_prefix(self):
        for name in object_at(self.value, "sets"):
            selected = self.binding(self.base / name / "child")
            self.assertEqual(selected[0], name)
            self.assertEqual(selected[1].name, name)
            self.assertEqual(selected[1].kind, "subscription" if name == "personal" else "api_key")
        with self.assertRaisesRegex(ValueError, "no project rule"):
            projects.selection(str(self.base / "acme-other"))
        object_at(self.projects, "projects")[str(self.base / "acme" / "nested")] = {"set": "beta"}
        self.write()
        self.assertEqual(self.binding(self.base / "acme/nested/child")[0], "beta")
        self.assertEqual(self.binding(self.base / "acme/other")[0], "acme")

    def test_symlink_cwd_and_ambiguous_canonical_rules(self):
        link = self.base / "alias"
        link.symlink_to(self.base / "acme", target_is_directory=True)
        self.assertEqual(self.binding(link / "child")[0], "acme")
        object_at(self.projects, "projects")[str(link)] = {"set": "beta"}
        self.write()
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            projects.selection(str(link))

    def test_missing_config_preserves_native_behavior_but_empty_config_fails_closed(self):
        self.config.unlink()
        self.config.with_name("projects.json").unlink()
        self.assertIsNone(projects.selection(str(self.base)))
        self.projects = {"projects": Record()}
        self.write({"licenses": Record(), "sets": Record()})
        with self.assertRaisesRegex(ValueError, "no project rule"):
            projects.selection(str(self.base))

    def test_false_or_omitted_pinned_still_selects_the_only_step(self):
        object_at(self.value, "sets", "acme")["pinned"] = False
        del object_at(self.value, "sets", "beta")["pinned"]
        self.write()
        self.assertEqual(self.binding(self.base / "acme")[1].name, "acme")
        self.assertEqual(self.binding(self.base / "beta")[1].name, "beta")

    def test_deferred_and_unknown_fields_are_rejected_without_echoing_values(self):
        for section, field in (
            ("root", "reserve_usd"),
            ("root", "budget_usd"),
            ("root", "unknown"),
            ("license", "period"),
            ("license", "budget_usd"),
            ("license", "unknown"),
            ("set", "session_cap_usd"),
            ("set", "reserve_usd"),
            ("set", "unknown"),
            ("step", "until"),
            ("step", "budget_usd"),
            ("step", "unknown"),
        ):
            with self.subTest(section=section, field=field):
                value = copy.deepcopy(self.value)
                target = {
                    "root": value,
                    "license": object_at(value, "licenses", "acme"),
                    "set": object_at(value, "sets", "acme"),
                    "step": object_at(value, "sets", "acme", "steps", 0),
                }[section]
                target[field] = self.secret
                self.write(value)
                with self.assertRaises(ValueError) as caught:
                    licenses.load()
                self.assertNotIn(self.secret, str(caught.exception))

    def test_credential_references_are_strict(self):
        for credential in (
            self.secret,
            None,
            list[object](),
            Record(),
            {"env": self.secret},
            {"env": "lowercase"},
            {"env": "A-B"},
            {"env": ""},
            {"env": "A=VALUE"},
            {"env": "A\n"},
            {"env": 12},
            {"env": "ACME_AUTH", "key": self.secret},
            {"directory": self.secret},
            {"helper": self.secret},
            {"keychain": self.secret},
            {"key": self.secret},
        ):
            with self.subTest(credential=credential):
                value = copy.deepcopy(self.value)
                object_at(value, "licenses", "acme")["credential"] = credential
                self.write(value)
                with self.assertRaises(ValueError) as caught:
                    licenses.load()
                self.assertNotIn(self.secret, str(caught.exception))
        object_at(self.value, "licenses", "personal")["credential"] = {"directory": self.secret}
        self.write()
        with self.assertRaisesRegex(ValueError, "subscription credentials"):
            licenses.load()

    def test_references_types_paths_and_unsupported_harnesses(self):
        variants: list[object] = []
        for key, value in (("harness", "codex"), ("harness", list[object]()), ("kind", "other"), ("kind", Record())):
            item = copy.deepcopy(self.value)
            object_at(item, "licenses", "acme")[key] = value
            variants.append(item)
        for steps in (
            list[object](),
            [{"license": "acme"}, {"license": "beta"}],
            [{"license": "absent"}],
            [{"license": list[object]()}],
            "acme",
        ):
            item = copy.deepcopy(self.value)
            object_at(item, "sets", "acme")["steps"] = steps
            variants.append(item)
        for key in ("licenses", "sets"):
            item = copy.deepcopy(self.value)
            item[key] = list[object]()
            variants.append(item)
        item = copy.deepcopy(self.value)
        object_at(item, "sets", "acme")["pinned"] = 1
        variants.extend((item, list[object](), Record(), {"licenses": Record()}))
        item = copy.deepcopy(self.value)
        object_at(item, "licenses", "beta", "credential")["env"] = "ACME_AUTH"
        variants.append(item)
        for value in variants:
            with self.subTest(value=value):
                self.write(value)
                with self.assertRaises(ValueError):
                    licenses.load()

    def test_duplicate_names_and_malformed_json_do_not_echo_input(self):
        for text in (
            '{"licenses":{"acme":{},"acme":{}},"sets":{}}',
            '{"licenses":{},"sets":{"a":{},"a":{}}}',
            '{"' + self.secret,
        ):
            self.config.write_text(text)
            with self.assertRaises(ValueError) as caught:
                licenses.load()
            self.assertNotIn(self.secret, str(caught.exception))

    def test_unreadable_or_dangling_config_does_not_disable_boundaries(self):
        with (
            patch.object(Path, "read_text", side_effect=PermissionError("private diagnostic")),
            self.assertRaisesRegex(ValueError, "configuration is unreadable"),
        ):
            licenses.load()
        self.config.unlink()
        self.config.symlink_to(self.base / "absent")
        with self.assertRaisesRegex(ValueError, "configuration is unreadable"):
            licenses.load()


class Launches(LicenseFixtures):
    @override
    def setUp(self):
        super().setUp()
        for target in ("delegate.registry.identity", "delegate.worker.identity"):
            context = patch(target, return_value=NATIVE.copy())
            context.start()
            self.addCleanup(context.stop)
        self.brief = self.base / "brief.txt"
        self.brief.write_text("Return the requested facts")
        self.registry = Registry()

    def request(self, name: str = "acme", selector: str = "") -> Request:
        with patch("delegate.harnesses.Adapter.ready", return_value=READY):
            request = run_request({"role": "scout", "model": selector}, str(self.base / name))
        return replace(request, brief=str(self.brief))

    def execute(
        self,
        request: Request,
        summary: agent.Summary | None = None,
        readiness: tuple[bool, str, Readiness] = READY,
        error: Exception | None = None,
    ) -> tuple[Path, Session, list[agent.LaunchSpec]]:
        directory = self.registry.create(request)
        specs: list[agent.LaunchSpec] = []

        def run(
            harness: agent.Harness, spec: agent.LaunchSpec, timeout: float, hooks: agent.RunHooks, **kwargs: object
        ) -> agent.RunOutcome:
            specs.append(spec)
            sink = kwargs["live"]
            if not isinstance(sink, ActivitySink):
                raise AssertionError("expected the session activity sink")
            sink.feed(Msg(text="synthetic activity " + self.secret, final=error is None))
            if error:
                raise error
            return agent.RunOutcome(rc=0, summary=summary or agent.Summary(rc=0, text="done", cost=0, res={"ref": "saved"}))

        with (
            patch("delegate.harnesses.Adapter.ready", return_value=readiness),
            patch("delegate.worker.agent.run", side_effect=run),
            patch("delegate.worker.git.snapshot", return_value={"unavailable": "fixture"}),
        ):
            worker.execute(directory)
        return directory, self.registry.read(directory, "result.json"), specs

    def test_tier_order_and_explicit_models_obey_boundary_before_readiness(self):
        with patch("delegate.harnesses.Adapter.ready", return_value=READY) as ready:
            request = run_request({"role": "scout"}, str(self.base / "acme"))
            expected = [routing.CATALOG[a] for a in routing.TIERS["low"] if routing.CATALOG[a][0] == "claude"]
            self.assertEqual([(request.harness, request.model), *request.fallback], expected)
            self.assertTrue(all(call.kwargs == {"auth": "api_key", "api_key_env": "ACME_AUTH"} for call in ready.call_args_list))
            ready.reset_mock()
            with self.assertRaisesRegex(ValueError, "license boundary: acme"):
                run_request({"role": "scout", "model": "sol"}, str(self.base / "acme"))
            ready.assert_not_called()
            with self.assertRaisesRegex(ValueError, "no project rule"):
                run_request({"role": "scout"}, str(self.base / "uncovered"))
            ready.assert_not_called()
            explicit = run_request({"role": "scout", "model": "opus"}, str(self.base / "acme"))
            self.assertEqual(explicit.fallback, ())
            self.assertEqual(explicit.license_name, "acme")

    def test_unavailable_or_missing_credentials_fail_before_session_creation(self):
        for selector in ("", "opus"):
            with (
                patch("delegate.harnesses.Adapter.ready", return_value=(False, self.secret, Readiness(state="not_ready"))),
                patch("delegate.worker.spawn") as spawn,
                self.assertRaises(ValueError) as caught,
            ):
                Server().run({"role": "scout", "model": selector, "brief": "task", "cwd": str(self.base / "acme")}, [])
            self.assertIn("license unavailable: acme", str(caught.exception))
            self.assertNotIn(self.secret, str(caught.exception))
            spawn.assert_not_called()
        with patch.dict(os.environ, ACME_AUTH=""), self.assertRaisesRegex(ValueError, "ACME_AUTH"):
            run_request({"role": "scout"}, str(self.base / "acme"))

    def test_no_client_launch_can_use_another_clients_license(self):
        for name in object_at(self.value, "sets"):
            request = self.request(name)
            directory, result, specs = self.execute(request)
            self.assertEqual(len(specs), 1)
            spec = specs[0]
            self.assertEqual(spec.cwd, str(self.base / name))
            self.assertEqual(result["identity"]["license_set"], name)
            self.assertEqual(result["launch"]["license_name"], name)
            self.assertEqual(result["launch"]["license_kind"], request.license_kind)
            self.assertEqual(self.registry.status(directory.name)["identity"]["license_set"], name)
            if name == "personal":
                self.assertNotIn("ANTHROPIC_API_KEY", spec.env)
                self.assertNotIn("--max-budget-usd", spec.argv)
            else:
                self.assertEqual(spec.env["ANTHROPIC_API_KEY"], self.env[name.upper() + "_AUTH"])
            self.assertFalse(set(self.env) & {"ACME_AUTH", "BETA_AUTH", "GAMMA_AUTH"} & spec.env.keys())
            tampered = replace(request, license_name="personal" if name != "personal" else "acme")
            _, failed, launches = self.execute(tampered)
            self.assertEqual(launches, [])
            self.assertEqual(failed["liveness"]["state"], "failed")

    def test_resume_pins_env_kind_set_and_license_and_rejects_removed_config(self):
        request = self.request()
        directory, _, _ = self.execute(request)
        server = Server()
        row = self.registry.status(directory.name)
        with patch.object(server, "launch", return_value="resumed") as launch, patch("delegate.server.observation", return_value="gone"):
            self.assertEqual(server.resume({"session": directory.name}, [row]), ("resumed", "Resumed"))
            resumed = launch.call_args.args[0]
            self.assertEqual(
                (resumed.license_set, resumed.license_name, resumed.license_kind, resumed.api_key_env),
                ("acme", "acme", "api_key", "ACME_AUTH"),
            )
            self.assertEqual(resumed.resume, "saved")
            self.assertEqual(resumed.fallback, ())
        original_projects = copy.deepcopy(self.projects)
        for mutation in ("source", "kind", "set", "license", "removed", "uncovered"):
            value = copy.deepcopy(self.value)
            self.projects = copy.deepcopy(original_projects)
            if mutation == "source":
                object_at(value, "licenses", "acme", "credential")["env"] = "REBOUND_AUTH"
            elif mutation == "kind":
                object_at(value, "licenses")["acme"] = {"harness": "claude", "kind": "subscription"}
            elif mutation == "set":
                object_at(self.projects, "projects")[str(self.base / "acme")] = {"set": "beta"}
            elif mutation == "license":
                del object_at(value, "licenses")["acme"]
                object_at(value, "sets", "acme", "steps", 0)["license"] = "beta"
            elif mutation == "uncovered":
                object_at(self.projects, "projects").clear()
            self.write(value)
            if mutation == "removed":
                self.config.unlink()
            with patch.object(server, "launch") as launch, self.assertRaises(ValueError):
                server.resume({"session": directory.name}, [row])
            launch.assert_not_called()

    def test_missing_or_empty_key_at_launch_has_no_harness_run(self):
        request = self.request()
        for value in (None, ""):
            with patch.dict(os.environ):
                if value is None:
                    os.environ.pop("ACME_AUTH", None)
                else:
                    os.environ["ACME_AUTH"] = value
                _, result, specs = self.execute(request)
                self.assertEqual(specs, [])
                self.assertEqual(result["liveness"]["state"], "failed")
                self.assertIn("ACME_AUTH", json.dumps(result))
                self.assertNotIn(self.secret, json.dumps(result))

    def test_exhaustion_and_unavailability_never_launch_a_fallback(self):
        request = replace(self.request(), fallback=(routing.CATALOG["sol"], routing.CATALOG["sonnet"]))
        _, result, specs = self.execute(request, agent.Summary(rc=1, vendor="Credit balance is too low", cost=0))
        self.assertEqual(len(specs), 1)
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertEqual(len(result["result"]["attempts"]), 1)
        outcome = result["result"].get("outcome")
        if outcome is None:
            self.fail("expected an exhaustion outcome")
        self.assertEqual(outcome["detail"], "license exhausted: acme")
        _, result, specs = self.execute(request, readiness=(False, self.secret, Readiness(state="not_ready")))
        self.assertEqual(specs, [])
        self.assertIn("license unavailable: acme", json.dumps(result))
        self.assertNotIn(self.secret, json.dumps(result))

    def test_launch_inputs_carry_only_the_selected_source_and_binding(self):
        request = self.request()
        state = session_record(attempt_id="a" * 32)
        harness = agent.ClaudeHarness(env={})
        with patch.object(harness, "launch_spec", wraps=harness.launch_spec) as launch:
            spec = worker.launch_spec(harness, request, state, worker_env(request.cwd), "/fake/claude", "task")
        inputs = launch.call_args.args[0]
        self.assertEqual((inputs.auth, inputs.api_key_env), ("api_key", "ACME_AUTH"))
        self.assertEqual(inputs.env["ACME_AUTH"], self.secret)
        self.assertNotIn("BETA_AUTH", inputs.env)
        self.assertEqual(spec.env["ANTHROPIC_API_KEY"], self.secret)

    def test_session_cap_carries_remaining_budget_across_attempts_and_resume(self):
        object_at(self.value, "sets", "acme")["session_cap_usd"] = 5
        self.write()
        request = replace(self.request(), assignment="shared-session")
        previous = self.registry.create(request)
        row = session_record(
            self.registry.read(previous, "state.json"),
            admitted_at=1,
            state="failed",
            cost_usd=1.25,
            cost_source="harness",
            reserved_usd=0,
        )
        self.registry.put(previous, "attempt-" + row["liveness"]["attempt_id"] + ".json", row)
        _, result, specs = self.execute(request, agent.Summary(rc=0, text="done", cost=3.75))
        self.assertEqual(specs[0].argv[specs[0].argv.index("--max-budget-usd") + 1], "3.75")
        self.assertEqual(result["usage"]["accounting"]["cost_usd"], 3.75)
        self.assertEqual(result["liveness"]["state"], "failed")
        self.assertIn("license acme session budget exhausted", json.dumps(result))
        _, failed, specs = self.execute(request)
        self.assertEqual(specs, [])
        self.assertEqual(failed["liveness"]["state"], "failed")
        self.assertIn("license acme session budget exhausted", json.dumps(failed))
        self.assertNotIn(self.secret, json.dumps(failed))

    def test_budget_failure_is_published_without_fallback_or_key_material(self):
        object_at(self.value, "licenses", "acme")["budget_usd"] = 1
        self.write()
        request = self.request()
        _, _, specs = self.execute(request, agent.Summary(rc=0, text="done", cost=1))
        self.assertEqual(len(specs), 1)
        _, failed, specs = self.execute(request)
        self.assertEqual(specs, [])
        self.assertEqual(failed["liveness"]["state"], "failed")
        self.assertIn("license set acme (acme): spent_usd", json.dumps(failed))
        self.assertNotIn(self.secret, json.dumps(failed))

    def test_prelaunch_failure_releases_reservation_but_executed_unknown_cost_blocks(self):
        object_at(self.value, "licenses", "acme")["budget_usd"] = 1
        self.write()
        request = self.request()
        _, _, specs = self.execute(request, readiness=(False, "offline", Readiness(state="not_ready")))
        self.assertEqual(specs, [])
        _, _, specs = self.execute(request, agent.Summary(rc=0, text="done", cost=None))
        self.assertEqual(len(specs), 1)
        _, failed, specs = self.execute(request)
        self.assertEqual(specs, [])
        self.assertIn("license acme cost unknown", json.dumps(failed))

    def test_synthetic_secret_scan_covers_activity_summaries_errors_and_artifacts(self):
        object_at(self.value, "licenses", "acme")["budget_usd"] = 10
        self.write()
        request = self.request()
        summary = agent.Summary(rc=0, text="echo " + self.secret, vendor=self.secret, cost=0, res={"nested": {"error": self.secret}})
        directory, result, _ = self.execute(request, summary)
        self.assertNotIn(self.secret, json.dumps(result))
        for path in directory.rglob("*"):
            if path.is_file():
                text = path.read_text(errors="replace")
                for name in ("ACME_AUTH", "BETA_AUTH", "GAMMA_AUTH"):
                    self.assertNotIn(self.env[name], text, str(path))
        self.assertIn("[REDACTED]", (directory / "activity.jsonl").read_text())
        _, failed, _ = self.execute(request, readiness=(False, self.secret, Readiness(state="not_ready")))
        self.assertNotIn(self.secret, json.dumps(failed))
        directory, failed, _ = self.execute(request, error=RuntimeError("synthetic launch error " + self.secret))
        self.assertEqual(failed["liveness"]["state"], "failed")
        self.assertNotIn(self.secret, json.dumps(failed))
        for path in directory.glob("*.json"):
            self.assertNotIn(self.secret, path.read_text())


class Environments(LicenseFixtures):
    def assert_sources_absent(self, env: Mapping[str, object]) -> None:
        self.assertFalse({"ACME_AUTH", "BETA_AUTH", "GAMMA_AUTH"} & env.keys())

    def test_worker_and_verifier_environments_drop_arbitrarily_named_sources(self):
        env = worker_env(str(self.base / "acme"))
        for name in ("ACME_AUTH", "BETA_AUTH", "GAMMA_AUTH"):
            self.assertNotIn(name, env)
        self.assertEqual(os.environ["ACME_AUTH"], self.secret)
        self.assertEqual(licenses.stripped(self.env), {key: value for key, value in self.env.items() if not key.endswith("_AUTH")})

    def test_readiness_gets_auth_names_but_no_real_source_values(self):
        with (
            patch.dict(os.environ, ANTHROPIC_API_KEY=self.secret, CLAUDE_CODE_OAUTH_TOKEN=self.env["BETA_AUTH"]),
            patch("delegate.harnesses.readiness", return_value=Readiness(state="ready")) as probe,
        ):
            harnesses.ADAPTERS["claude"].ready("fixture", dict(os.environ), auth="api_key", api_key_env="ACME_AUTH")
        env = probe.call_args.args[1]
        self.assertNotEqual(env["ACME_AUTH"], self.secret)
        self.assertNotIn("BETA_AUTH", env)
        self.assertNotIn("GAMMA_AUTH", env)
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)
        self.assertEqual(probe.call_args.kwargs, {"model": "fixture", "auth": "api_key", "api_key_env": "ACME_AUTH"})
        with patch("delegate.harnesses.readiness", return_value=Readiness(state="ready")) as probe:
            harnesses.ADAPTERS["codex"].ready("fixture", dict(os.environ))
        self.assertFalse({"ACME_AUTH", "BETA_AUTH", "GAMMA_AUTH"} & probe.call_args.args[1].keys())

    def test_snapshot_policy_and_quota_helpers_receive_no_configured_sources(self):
        with patch("delegate.git.invoke", return_value=subprocess.CompletedProcess([], 0, stdout=b"")) as child:
            self.assertEqual(list(git._git_files(self.base, self.base)), [])
        self.assert_sources_absent(child.call_args.kwargs["env"])
        with patch("delegate.policy.invoke", return_value=subprocess.CompletedProcess([], 0, stdout="")) as child:
            self.assertEqual(policy._ps("-p", "123"), "")
        self.assert_sources_absent(child.call_args.kwargs["env"])
        with patch("delegate.harnesses.Adapter.make") as make:
            make.return_value.quota.return_value = ()
            self.assertEqual(quota.snapshot(), {})
        for call in make.call_args_list:
            self.assert_sources_absent(call.args[0])
