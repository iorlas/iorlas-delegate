"""Fixed IDs, local tiers and readiness; no installed CLIs or credentials."""

import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from any_agent.version import harness_version
from app_dirs import config_dir
from hermetic import HANG_CAP
from rebuild.network_cases import ROOT, install_fake_claude

from delegate import harnesses, routing
from delegate.process import invoke
from delegate.registry import Request
from delegate.server import Server, run_request


class Routing(unittest.TestCase):
    def models(self, value: object):
        path = config_dir("delegate") / "models.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_catalog_aliases_are_unique_and_profiles_share_cli_limits(self):
        aliases = [alias for adapter in harnesses.ADAPTERS.values() for alias in adapter.models]
        self.assertEqual(len(aliases), len(set(aliases)))
        self.assertEqual(set(aliases), set(routing.CATALOG))
        for name, adapter in harnesses.ADAPTERS.items():
            with self.subTest(harness=name):
                instance = adapter.make({}, Path.home() / name)
                self.assertIsInstance(instance, adapter.cli)
                self.assertEqual(instance.kind, adapter.cli.kind)
                self.assertEqual(instance.limits, adapter.cli.limits)
                if adapter.profile is not None:
                    if not isinstance(instance, agent.OpenCodeHarness):
                        raise AssertionError("profile requires its declared CLI")
                    self.assertEqual(instance.profile, adapter.profile)

    def test_adapter_access_derives_sandbox_and_short_label(self):
        for name, adapter in harnesses.ADAPTERS.items():
            for write in (False, True):
                for mode in adapter.modes:
                    with self.subTest(harness=name, write=write, mode=mode):
                        sandbox, label = adapter.access(write, mode)
                        if name == "codex":
                            expected = "read-only" if not write else "danger-full-access" if mode == "open" else "workspace-write"
                            self.assertEqual((sandbox, label), (expected, expected))
                            self.assertEqual(adapter.access(write, sandbox), (sandbox, label))
                        else:
                            self.assertEqual(sandbox, "" if name == "pi" else "workspace-write" if write else "read-only")
                            self.assertEqual(label, mode)
        self.assertEqual(harnesses.ADAPTERS["codex"].access(False, "danger-full-access"), ("read-only", "read-only"))

    def test_unknown_harness_names_raise(self):
        with self.assertRaises(KeyError):
            Request("unknown", "", "", ".", "")
        with self.assertRaises(KeyError):
            routing.apply(Request("", "", "", ".", "", role="scout"), ("unknown", ""))

    def test_defaults_and_tier_selection(self):
        self.assertEqual(routing.tiers(), routing.TIERS)
        self.models({"tiers": {}})
        self.assertEqual(routing.tiers(), routing.TIERS)
        with patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
            for role, (tier, effort) in routing.ROLES.items():
                with self.subTest(role=role):
                    request = run_request({"role": role}, ".")
                    pairs = tuple(routing.CATALOG[a] for a in routing.TIERS[tier])
                    self.assertEqual((request.harness, request.model), pairs[0])
                    self.assertEqual(request.fallback, pairs[1:])
                    self.assertEqual(request.effort, effort)
                    self.assertEqual(request.write, role == "build")
                    self.assertEqual(request.sandbox, "danger-full-access" if request.write else "read-only")

    def test_sandbox_defaults_overrides_and_role_permissions(self):
        expected = {name: "sandboxed" if harnesses.ADAPTERS[name].profile is not None else "open" for name in harnesses.ADAPTERS}
        self.assertEqual(routing.sandbox(), expected)
        for mode in ("open", "sandboxed"):
            self.models({"sandbox": {"codex": mode}})
            self.assertEqual(routing.tiers(), routing.TIERS)
            self.assertEqual(routing.sandbox(), dict(expected, codex=mode))
            with patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
                for role in routing.ROLES:
                    request = run_request({"role": role}, ".")
                    self.assertEqual(request.write, role == "build")
                    build_sandbox = "danger-full-access" if mode == "open" else "workspace-write"
                    self.assertEqual(request.sandbox, build_sandbox if request.write else "read-only")
        self.assertEqual(routing.sandbox({"XDG_CONFIG_HOME": str(Path.home() / "other")}), expected)

    def test_local_tiers_are_partial_exact_and_selection_never_writes(self):
        self.models({"tiers": {"high": ["astra", "sol"], "low": []}})
        path = config_dir("delegate") / "models.json"
        before = path.read_bytes()
        with patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
            self.assertEqual(routing.select("think"), (routing.CATALOG["astra"], routing.CATALOG["sol"]))
            self.assertEqual(routing.tiers()["mid"], routing.TIERS["mid"])
            with self.assertRaisesRegex(ValueError, "low.*empty"):
                routing.select("scout")
            with self.assertRaisesRegex(ValueError, "not in any tier"):
                run_request({"role": "think", "model": "opus"}, ".")
        self.assertEqual(path.read_bytes(), before)

    def test_invalid_models_config(self):
        invalid: tuple[tuple[object, str], ...] = (
            ({"tiers": {"invented": []}}, "unknown tier: invented"),
            ({"tiers": {"high": ["invented"]}}, "unknown alias: 'invented'"),
            ({"tiers": {"high": ["sol", "sol"]}}, "duplicate alias.*high"),
            ({"tiers": {"high": "sol"}}, "tier must be a list: high"),
            ({"tiers": {"high": [None]}}, "unknown alias: None"),
            ({"tiers": {}, "other": {}}, "only tiers, sandbox, providers, training and context objects"),
            ({"tiers": []}, "a tiers object"),
            ({"sandbox": []}, "a sandbox object"),
            ({"sandbox": {"typo": "open"}}, "unknown sandbox harness: typo"),
            ({"sandbox": {"codex": "typo"}}, "open or sandboxed: codex"),
            ({"sandbox": {"grok": "open"}}, "unsupported by harness: grok"),
            ({"sandbox": {"claude": "sandboxed"}}, "unsupported by harness: claude"),
            ([], "only tiers, sandbox, providers, training and context objects"),
        )
        for value, error in invalid:
            with self.subTest(value=value):
                self.models(value)
                with self.assertRaisesRegex(ValueError, error):
                    routing.tiers()
        (config_dir("delegate") / "models.json").write_text("{")
        with self.assertRaises(ValueError):
            routing.tiers()

    def test_only_ready_models_count_and_errors_list_each_model(self):
        def ready(n: harnesses.Adapter, m: str, e: dict[str, str]):
            return n is harnesses.ADAPTERS["grok"], "unavailable", Readiness(state="ready", executable="/fake")

        with patch(
            "delegate.harnesses.Adapter.ready",
            autospec=True,
            side_effect=ready,
        ):
            self.assertEqual(routing.select("scout"), (routing.CATALOG["grok"],))
            with self.assertRaisesRegex(ValueError, "no ready model in high") as caught:
                routing.select("think")
            for alias in routing.TIERS["high"]:
                self.assertIn(alias + ": unavailable", str(caught.exception))
        with patch("delegate.harnesses.readiness", return_value=Readiness(state="unverified", reason="unknown")):
            self.assertFalse(harnesses.ADAPTERS["codex"].ready("", dict(os.environ))[0])

    def test_readiness_admission_uses_typed_state(self):
        for name in ("codex", "deepseek", "pi"):
            for state in ("ready", "unverified", "not_ready"):
                with (
                    self.subTest(name=name, state=state),
                    patch(
                        "delegate.harnesses.readiness", return_value=Readiness(state=state, reason="same words", executable="/cli")
                    ) as probe,
                ):
                    ok, reason, exe = harnesses.ADAPTERS[name].ready("model", {})
                    self.assertEqual(ok, state == "ready" or (name == "pi" and state == "unverified"))
                    self.assertEqual(exe.executable, "/cli")
                    self.assertEqual(exe.state, state)
                    self.assertEqual(reason, "" if state == "ready" else "provider login unverified: same words" if ok else "same words")
                    self.assertEqual(probe.call_args.kwargs, {"model": "model"})

    def test_named_model_is_pinned_and_keeps_role_permissions(self):
        with patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/bin/x"))):
            for selector in ("Opus", "claude-opus-5-5", "claude:claude-opus-5-5"):
                named = run_request({"role": "build", "model": selector}, ".")
                self.assertEqual((named.harness, named.model), routing.CATALOG["opus"])
                self.assertEqual(named.fallback, ())
                self.assertEqual((named.effort, named.write, named.requested), ("medium", True, selector))
            named = run_request({"role": "build", "model": "sol"}, ".")
            self.assertEqual(named.fallback, ())
            named = run_request({"role": "think", "model": "Luna"}, ".")
            self.assertEqual(named.fallback, ())
            self.assertEqual(named.effort, "high")
            custom = run_request({"role": "scout", "model": "claude:fixture"}, ".")
            self.assertEqual(custom.model, "fixture")
            self.assertEqual(custom.fallback, ())
        self.assertEqual(routing.resolve("FABLE"), ("claude", "fable"))
        with self.assertRaisesRegex(ValueError, "unknown model 'gpt-9'; use sol, luna, astra"):
            run_request({"role": "scout", "model": "gpt-9"}, ".")
        with self.assertRaisesRegex(ValueError, "unknown role: nobody"):
            run_request({"role": "nobody", "model": "sol"}, ".")

    def test_named_model_in_overridden_tiers_is_pinned(self):
        self.models({"tiers": {"high": ["sol"], "mid": ["astra", "sonnet"]}})
        with patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
            named = run_request({"role": "scout", "model": "astra"}, ".")
        self.assertEqual((named.harness, named.model), routing.CATALOG["astra"])
        self.assertEqual(named.fallback, ())
        self.assertEqual((named.effort, named.write), ("low", False))

    def test_unready_named_model_errors_before_session_creation(self):
        with patch.dict(os.environ, DELEGATE_DATA_DIR=str(Path.home() / "data")):
            server = Server()
        versions = harness_version("pi", "0.0.0", None)
        reason = "pi version drifted: pinned 1.10.0, found 0.0.0"
        probe = Readiness(state="not_ready", reason=reason, harness_version=versions)
        for selector in ("qwen", "m5/qwen4-oq4e", "pi:m5/qwen4-oq4e", "pi:custom/id", "astra"):
            with (
                self.subTest(selector=selector),
                patch("delegate.harnesses.Adapter.ready", return_value=(False, reason, probe)) as ready,
                patch.object(server, "launch") as launch,
                self.assertRaises(ValueError) as caught,
            ):
                server.run({"role": "scout", "model": selector, "brief": "task", "cwd": str(Path.home())}, [])
            self.assertEqual(str(caught.exception), f"model {selector} is not ready: {reason}; upgrade: {versions.upgrade}")
            ready.assert_called_once()
            launch.assert_not_called()
            self.assertEqual(server.registry.list_all(), [])
        with (
            patch("delegate.harnesses.Adapter.ready", return_value=(False, "no login", Readiness(state="not_ready"))),
            self.assertRaisesRegex(ValueError, "^model opus is not ready: no login$"),
        ):
            run_request({"role": "scout", "model": "opus"}, ".")

    def test_readiness_ignores_ambient_routing_variables_like_the_launch_does(self):
        binary = install_fake_claude(Path.home())
        env = {"HOME": str(Path.home()), "PATH": str(binary.parent), "ANTHROPIC_BASE_URL": "https://proxy.invalid"}
        ready, why, _ = harnesses.ADAPTERS["claude"].ready("fixture", env)
        self.assertTrue(ready, why)

    def test_real_stdio_fixture_passes_readiness_and_still_runs_its_scenario(self):
        home = Path.home()
        binary = install_fake_claude(home)
        env = {"HOME": str(home), "PATH": str(binary.parent), "PYTHONPATH": str(ROOT / "src")}  # no ambient routing variables
        ready, why, exe = harnesses.ADAPTERS["claude"].ready("fixture", env)
        self.assertTrue(ready, why)
        self.assertEqual(exe.executable, str(binary))
        self.assertEqual(exe.version, "2.1.0")
        install_fake_claude(home, scenario="normal")
        run = invoke(
            subprocess.run,
            [str(exe.executable), "-p", "--model", "fixture"],
            env=env,
            input="fake task",
            capture_output=True,
            text=True,
            timeout=HANG_CAP,
            check=True,
        )
        rows = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual(rows[0]["message"]["content"][0]["type"], "tool_use")
        self.assertEqual(rows[-1]["type"], "result")
        self.assertEqual(rows[-1]["result"], "fake answer")
