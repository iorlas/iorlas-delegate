"""Fixed IDs, local tiers and readiness; no installed CLIs or credentials."""

import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from app_dirs import config_dir
from rebuild.network_cases import ROOT, install_fake_claude

from delegate import harnesses, routing
from delegate.process import invoke
from delegate.server import run_request


class Routing(unittest.TestCase):
    def models(self, value: object):
        path = config_dir("delegate") / "models.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_defaults_and_tier_selection(self):
        self.assertEqual(routing.tiers(), routing.TIERS)
        self.models({"tiers": {}})
        self.assertEqual(routing.tiers(), routing.TIERS)
        with patch("delegate.harnesses.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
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
        expected = {name: "sandboxed" if name in harnesses.PROFILES else "open" for name in harnesses.NAMES}
        self.assertEqual(routing.sandbox(), expected)
        for mode in ("open", "sandboxed"):
            self.models({"sandbox": {"codex": mode}})
            self.assertEqual(routing.tiers(), routing.TIERS)
            self.assertEqual(routing.sandbox(), dict(expected, codex=mode))
            with patch("delegate.harnesses.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
                for role in routing.ROLES:
                    request = run_request({"role": role}, ".")
                    self.assertEqual(request.write, role == "build")
                    mapped = "workspace-write" if request.write else "read-only"
                    self.assertEqual(request.sandbox, "danger-full-access" if mode == "open" and request.write else mapped)
        self.assertEqual(routing.sandbox({"XDG_CONFIG_HOME": str(Path.home() / "other")}), expected)

    def test_local_tiers_are_partial_exact_and_selection_never_writes(self):
        self.models({"tiers": {"high": ["astra", "sol"], "low": []}})
        path = config_dir("delegate") / "models.json"
        before = path.read_bytes()
        with patch("delegate.harnesses.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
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
            ({"tiers": {}, "other": {}}, "only tiers, sandbox and providers objects"),
            ({"tiers": []}, "a tiers object"),
            ({"sandbox": []}, "a sandbox object"),
            ({"sandbox": {"typo": "open"}}, "unknown sandbox harness: typo"),
            ({"sandbox": {"codex": "typo"}}, "open or sandboxed: codex"),
            ({"sandbox": {"grok": "open"}}, "unsupported by harness: grok"),
            ({"sandbox": {"claude": "sandboxed"}}, "unsupported by harness: claude"),
            ([], "only tiers, sandbox and providers objects"),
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
        def ready(n: str, m: str, e: dict[str, str]):
            return n == "grok", "unavailable", Readiness(state="ready", executable="/fake")

        with patch(
            "delegate.harnesses.ready",
            side_effect=ready,
        ):
            self.assertEqual(routing.select("scout"), (routing.CATALOG["grok"],))
            with self.assertRaisesRegex(ValueError, "no ready model in high") as caught:
                routing.select("think")
            for alias in routing.TIERS["high"]:
                self.assertIn(alias + ": unavailable", str(caught.exception))
        with patch("delegate.harnesses.readiness", return_value=Readiness(state="unverified", reason="unknown")):
            self.assertFalse(harnesses.ready("codex", "", dict(os.environ))[0])

    def test_readiness_admission_uses_typed_state(self):
        for name in ("codex", "deepseek", "pi"):
            for state in ("ready", "unverified", "not_ready"):
                with (
                    self.subTest(name=name, state=state),
                    patch(
                        "delegate.harnesses.readiness", return_value=Readiness(state=state, reason="same words", executable="/cli")
                    ) as probe,
                ):
                    ok, reason, exe = harnesses.ready(name, "model", {})
                    self.assertEqual(ok, state == "ready" or (name == "pi" and state == "unverified"))
                    self.assertEqual(exe.executable, "/cli")
                    self.assertEqual(exe.state, state)
                    self.assertEqual(reason, "" if state == "ready" else "provider login unverified: same words" if ok else "same words")
                    self.assertEqual(probe.call_args.kwargs, {"model": "model"})

    def test_named_model_sets_tier_and_runs_first_with_same_tier_fallback(self):
        with patch("delegate.harnesses.ready", return_value=(True, "", Readiness(state="ready", executable="/bin/x"))):
            for selector in ("Opus", "claude-opus-5-5", "claude:claude-opus-5-5"):
                named = run_request({"role": "build", "model": selector}, ".")
                self.assertEqual((named.harness, named.model), routing.CATALOG["opus"])
                self.assertEqual(named.fallback, tuple(routing.CATALOG[a] for a in ("sol", "astra", "fable")))
                self.assertEqual((named.effort, named.write, named.requested), ("medium", True, selector))
            named = run_request({"role": "build", "model": "sol"}, ".")
            self.assertEqual(named.fallback, tuple(routing.CATALOG[a] for a in routing.TIERS["high"][1:]))
            named = run_request({"role": "think", "model": "Luna"}, ".")
            self.assertEqual(named.fallback, tuple(routing.CATALOG[a] for a in routing.TIERS["low"][1:]))
            self.assertEqual(named.effort, "high")
            custom = run_request({"role": "scout", "model": "claude:fixture"}, ".")
            self.assertEqual(custom.model, "fixture")
            self.assertEqual(custom.fallback, tuple(routing.CATALOG[a] for a in routing.TIERS["low"]))
        self.assertEqual(routing.resolve("FABLE"), ("claude", "fable"))
        with self.assertRaisesRegex(ValueError, "unknown model 'gpt-9'; use sol, luna, astra"):
            run_request({"role": "scout", "model": "gpt-9"}, ".")
        with self.assertRaisesRegex(ValueError, "unknown role: nobody"):
            run_request({"role": "nobody", "model": "sol"}, ".")

    def test_named_model_uses_its_overridden_tier(self):
        self.models({"tiers": {"high": ["sol"], "mid": ["astra", "sonnet"]}})
        with patch("delegate.harnesses.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))):
            named = run_request({"role": "scout", "model": "astra"}, ".")
        self.assertEqual((named.harness, named.model), routing.CATALOG["astra"])
        self.assertEqual(named.fallback, (routing.CATALOG["sonnet"],))
        self.assertEqual((named.effort, named.write), ("low", False))

    def test_named_unavailable_falls_back_in_tier_order_never_lower(self):
        def ready(h: str, m: str, e: dict[str, str]):
            return m != "gpt-6.3-astra", "no login", Readiness(state="ready", executable="/fake")

        def unready(h: str, m: str, e: dict[str, str]):
            return m == "gpt-6-luna", "no login", Readiness(state="ready", executable="/fake")

        with patch(
            "delegate.harnesses.ready",
            side_effect=ready,
        ):
            request = run_request({"role": "scout", "model": "astra"}, ".")
            self.assertEqual((request.harness, request.model), routing.CATALOG["sol"])
            self.assertEqual(request.fallback, (routing.CATALOG["opus"], routing.CATALOG["fable"]))
            self.assertEqual(request.requested, "astra")
        with (
            patch(
                "delegate.harnesses.ready",
                side_effect=unready,
            ),
            self.assertRaisesRegex(ValueError, "no ready model in high"),
        ):
            run_request({"role": "scout", "model": "astra"}, ".")

    def test_real_stdio_fixture_passes_readiness_and_still_runs_its_scenario(self):
        home = Path.home()
        binary = install_fake_claude(home)
        env = dict(os.environ, PATH=str(binary.parent), PYTHONPATH=str(ROOT / "src"))
        ready, why, exe = harnesses.ready("claude", "fixture", env)
        self.assertTrue(ready, why)
        self.assertEqual(exe.executable, str(binary))
        install_fake_claude(home, scenario="normal")
        run = invoke(
            subprocess.run,
            [str(exe.executable), "-p", "--model", "fixture"],
            env=env,
            input="fake task",
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        rows = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual(rows[0]["message"]["content"][0]["type"], "tool_use")
        self.assertEqual(rows[-1]["type"], "result")
        self.assertEqual(rows[-1]["result"], "fake answer")
