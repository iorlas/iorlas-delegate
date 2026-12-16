"""PI admission, explicit routing and stream observations without credentials or real provider requests."""

import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from any_agent.version import PI_PIN
from app_dirs import config_dir
from sessions import session_record

from delegate import harnesses, routing, worker
from delegate import policy as worker_policy
from delegate.registry import Registry, Request
from delegate.server import Server, run_request


class Pi(unittest.TestCase):
    def executable(self, version: str = PI_PIN, code: int = 0):
        path = Path.home() / "bin" / "pi"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\n[ \"$1\" = --version ] || exit 9\nprintf '%s\\n' '{version}'\nexit {code}\n")
        path.chmod(0o755)
        return path, {"PATH": str(path.parent), "HOME": str(Path.home())}

    def test_readiness_requires_executable_and_exact_supported_version(self):
        self.assertFalse(harnesses.ADAPTERS["pi"].ready("", {"PATH": ""})[0])
        for version, code, detail in (
            ("1.8.1", 0, "found 1.8.1"),
            ("unknown", 0, "no version reported"),
            (PI_PIN, 1, "no version reported"),
        ):
            with self.subTest(version=version, code=code):
                _exe, env = self.executable(version, code)
                ok, why, found = harnesses.ADAPTERS["pi"].ready("", env)
                self.assertFalse(ok)
                self.assertIn(f"pinned {PI_PIN}", why)
                self.assertIn(detail, why)
                self.assertEqual(found.executable, str(_exe))

    def test_ambiguous_login_is_ready_but_explicitly_unverified(self):
        exe, env = self.executable()
        ok, why, found = harnesses.ADAPTERS["pi"].ready("openai/gpt-4o-mini", env)
        self.assertTrue(ok, why)
        self.assertIn("login unverified", why)
        self.assertEqual(found.executable, str(exe))
        with patch.object(agent.PiHarness, "login_probe", return_value=(False, "provider logged out")):
            self.assertEqual(harnesses.ADAPTERS["pi"].ready("", env)[:2], (False, "provider logged out"))

    def test_alias_and_qualified_model_are_explicit_choices(self):
        self.assertEqual(routing.resolve(" PI "), ("pi", ""))
        self.assertEqual(routing.resolve("PI:provider/model-id"), ("pi", "provider/model-id"))
        self.assertIsNone(harnesses.ADAPTERS["pi"].profile)
        with patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
            for role, (_, effort) in routing.ROLES.items():
                self.assertTrue(all(pair[0] != "pi" for pair in routing.select(role)))
                for selector, model in (("pi", ""), ("pi:provider/model-id", "provider/model-id")):
                    request = run_request({"role": role, "model": selector}, ".")
                    self.assertEqual((request.harness, request.model, request.effort), ("pi", model, effort))
                    self.assertEqual(request.fallback, ())
                    self.assertEqual(request.write, role == "build")
                    self.assertEqual(request.sandbox, "")

    def test_models_config_refuses_sandboxed_pi(self):
        path = config_dir("delegate") / "models.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"sandbox": {"pi": "sandboxed"}}))
        with self.assertRaisesRegex(ValueError, "unsupported by harness: pi: sandboxed"):
            routing.settings()
        path.write_text(json.dumps({"sandbox": {"pi": "open"}}))
        self.assertEqual(routing.sandbox()["pi"], "open")

    def test_qwen_aliases_are_low_tier_explicit_only_with_no_cross_fallback(self):
        pairs = (("qwen", "m5/qwen4-oq4e"), ("qwen-open", "m5/qwen4-uncensored"))
        with patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
            for alias, model in pairs:
                for selector in (alias.upper(), model, "pi:" + model):
                    self.assertEqual(routing.resolve(selector), ("pi", model))
                    for role, (_, effort) in routing.ROLES.items():
                        request = run_request({"role": role, "model": selector}, ".")
                        self.assertEqual((request.harness, request.model, request.effort), ("pi", model, effort))
                        self.assertEqual(request.fallback, ())
                        self.assertEqual(request.sandbox, "")
            path = config_dir("delegate") / "models.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"tiers": {t: ["pi", "qwen", "qwen-open", "luna"] for t in routing.TIERS}}))
            for role in routing.ROLES:
                self.assertEqual(routing.select(role), (routing.CATALOG["luna"],))
                self.assertEqual(routing.select(role, selector="qwen"), (routing.CATALOG["qwen"],))

        def unavailable(h: harnesses.Adapter, m: str, e: dict[str, str]):
            return h is harnesses.ADAPTERS["pi"], "absent", Readiness(state="not_ready")

        with patch("delegate.harnesses.Adapter.ready", autospec=True, side_effect=unavailable) as probe:
            for role in routing.ROLES:
                with self.assertRaisesRegex(ValueError, "no ready model"):
                    routing.select(role)
            self.assertTrue(all(call.args[0] is not harnesses.ADAPTERS["pi"] for call in probe.call_args_list))

    def test_qwen_readiness_uses_existing_pi_probe(self):
        _, env = self.executable()
        for alias in routing.EXPLICIT_TIERS:
            with patch.object(agent.PiHarness, "login_probe", return_value=(None, "provider check")) as probe:
                ok, why, _ = harnesses.ADAPTERS[routing.resolve(alias)[0]].ready(routing.resolve(alias)[1], env)
                self.assertTrue(ok, why)
                self.assertIn("provider login unverified", why)
                probe.assert_called_once()

    def test_sessions_models_lists_explicit_pi_with_readiness_warning(self):
        def ready(harness: harnesses.Adapter, model: str, env: dict[str, str]):
            return (
                (True, "provider login unverified", Readiness(state="ready", executable="/fake"))
                if harness is harnesses.ADAPTERS["pi"]
                else (False, "absent", Readiness(state="not_ready"))
            )

        server = Server()
        with (
            patch("delegate.harnesses.Adapter.ready", autospec=True, side_effect=ready),
            patch.object(server.web, "start", return_value=""),
        ):
            result = server.call("sessions", {"scope": "models"})
        text = result["content"][0]["text"]
        self.assertIn("pi: open", text)
        self.assertIn("pi = pi/native (explicit only; ready; provider login unverified)", text)
        self.assertIn("qwen = pi/m5/qwen4-oq4e (low; explicit only; ready; provider login unverified)", text)
        self.assertIn(
            "qwen-open = pi/m5/qwen4-uncensored (low; explicit only; ready; provider login unverified; "
            "uncensored: not for unattended or write roles)",
            text,
        )

    def test_launch_and_resume_use_pi_access_and_keep_role_contract(self):
        exe, env = self.executable()
        for role in routing.ROLES:
            request = routing.apply(Request("", "", "", str(Path.home()), "", role=role), ("pi", "provider/model"))
            for resume in (None, "saved-session"):
                spec = worker.launch_spec(
                    harnesses.ADAPTERS["pi"].make(env),
                    replace(request, resume=resume),
                    session_record(attempt_id="attempt"),
                    env,
                    str(exe),
                    "the task",
                )
                self.assertIn(worker_policy.brief_instruction(request.brief), spec.argv)
                self.assertIn("--no-approve", spec.argv)
                self.assertNotIn("--approve", spec.argv)
                self.assertEqual(spec.argv[spec.argv.index("--model") + 1], "provider/model")
                tools = spec.argv[spec.argv.index("--tools") + 1].split(",")
                self.assertEqual("write" in tools, role == "build")
                self.assertEqual("bash" in tools, role == "build")
                self.assertEqual(spec.argv[spec.argv.index("--thinking") + 1], routing.ROLES[role][1])
                self.assertIn(resume or "attempt", spec.argv)
                self.assertEqual("Return your whole result" in spec.stdin, role != "build")

    def test_worker_checks_bash_and_json_tool_paths_after_execution(self):
        exe, env = self.executable()
        brief = Path.home() / "brief"
        brief.write_text("inspect")
        for role in routing.ROLES:
            request = routing.apply(Request("", "", "", str(Path.home()), str(brief), role=role), ("pi", ""))
            registry = Registry()
            with patch("delegate.registry.identity", return_value={}):
                directory = registry.create(request)
            request = replace(request, exe=str(exe), harness_root=str(directory / "harness"))
            sink = worker.ActivitySink(registry, directory, "attempt", 10000)

            def run(
                harness: agent.Harness,
                spec: agent.LaunchSpec,
                timeout: float,
                hooks: agent.RunHooks,
                *,
                live: agent.LiveSink,
                policy: worker_policy.Filter,
            ):
                self.assertIs(type(harness), agent.PiHarness)
                self.assertTrue(policy.after_fact)
                secret = "/private/" + ".s" + "sh/key"
                cases = (
                    ("bash", {"command": "touch project-file"}, False),
                    ("write", {"path": "report.txt", "content": secret}, False),
                    ("grep", {"path": ".", "pattern": secret}, False),
                    ("bash", {"command": "kill 123"}, False),
                    ("bash", {"command": "cat " + secret}, True),
                    ("read", {"path": secret}, True),
                )
                for name, args, stops in cases:
                    events = harness.parse_line(
                        json.dumps({"type": "tool_execution_start", "toolCallId": "t", "toolName": name, "args": args})
                    )
                    supervisor = agent.Supervisor(harness, policy=policy)
                    self.assertEqual(supervisor.feed(events), stops, (name, args))
                return agent.RunOutcome(rc=0, summary=agent.Summary(rc=0))

            with patch.dict(os.environ, env), patch("delegate.worker.agent.run", side_effect=run):
                result = worker.run_attempt(registry, directory, request, session_record(attempt_id="attempt"), sink, "inspect")
            self.assertNotIn("error", result)
            if role != "build":
                self.assertTrue(result["result"]["policy_findings"])

    def test_missing_provider_credentials_surface_in_attempt_outcome(self):
        harness = harnesses.ADAPTERS["pi"].make({})
        summary = harness.summary(1, "", "No API key found for openai.", None, False)
        outcome = agent.attempt_outcome(agent.RunOutcome(rc=1, summary=summary), harness="pi").classification
        self.assertIsNotNone(outcome)
        if outcome is None:
            raise AssertionError
        self.assertIn("No API key found for openai", outcome.detail)
