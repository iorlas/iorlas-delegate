"""Synthetic auth failures carry recovery advice without probing real logins."""

import unittest
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401
from any_agent.classify import Outcome
from any_agent.readiness import Readiness

from delegate import catalog, evidence, harnesses, policy, routing
from delegate.attempt import attempt_result
from delegate.server import models_text


class LoginHints(unittest.TestCase):
    def test_provider_hints_name_opencode_and_exact_login_command(self):
        for harness, provider in (("grok", "xai"), ("zai", "zai")):
            with self.subTest(harness=harness):
                self.assertEqual(
                    catalog.login_hint(harness),
                    f"sign in: opencode auth login --provider {provider} (OpenCode login, not the Grok or Z.ai CLI)",
                )

    def test_logged_out_outcomes_for_every_harness(self):
        for harness in harnesses.ADAPTERS:
            for classified in (True, False):
                with self.subTest(harness=harness, classified=classified):
                    final = agent.AttemptResult(
                        outcome=agent.AttemptOutcome(
                            state="failed",
                            reason="logged_out",
                            detail="login expired",
                            classification=Outcome("logged_out", "login expired", "stderr") if classified else None,
                        ),
                        summary=agent.Summary(rc=1),
                    )
                    result = attempt_result(final, policy.Filter(read_only=False), "", harness)
                    hint = "sign in: " + catalog.LOGIN_COMMAND[harness]
                    self.assertIn(hint, result["result"]["problems"])
                    self.assertIn(hint, (result["result"]["outcome"] or {})["detail"])
                    self.assertIn(hint, evidence.result_text(result))
                    self.assertEqual(result["liveness"]["state"], "failed")

    def test_readiness_login_failures_reach_model_listing(self):
        probe = Readiness(state="not_ready", stage="login", reason="login expired")
        with patch("delegate.harnesses.Adapter.ready", return_value=(False, probe.reason, probe)):
            text = models_text()
            for alias, (harness, model) in catalog.CATALOG.items():
                with self.subTest(alias=alias):
                    ok, detail, _ = routing.ready_model((harness, model), {})
                    self.assertFalse(ok)
                    self.assertIn("sign in: " + catalog.LOGIN_COMMAND[harness], detail)
                    line = text.split(f"{alias} = {harness}/", 1)[1].split(" = ", 1)[0]
                    self.assertIn(detail, line)

    def test_other_failures_do_not_suggest_login(self):
        probe = Readiness(state="not_ready", stage="executable", reason="CLI absent")
        with patch("delegate.harnesses.Adapter.ready", return_value=(False, probe.reason, probe)):
            self.assertEqual(routing.ready_model(("grok", ""), {})[:2], (False, "CLI absent"))
        final = agent.AttemptResult(outcome=agent.AttemptOutcome(state="failed", reason="crash"), summary=agent.Summary(rc=1))
        result = attempt_result(final, policy.Filter(read_only=False), "", "grok")
        self.assertNotIn("sign in:", evidence.result_text(result))

    def test_execution_lane_retains_placeholder_command(self):
        final = agent.AttemptResult(outcome=agent.AttemptOutcome(state="failed", reason="logged_out"), summary=agent.Summary(rc=1))
        result = attempt_result(final, policy.Filter(read_only=False), "", "claude", "client")
        detail = (result["result"]["outcome"] or {})["detail"]
        self.assertIn('CLAUDE_CONFIG_DIR="<absolute-login-folder>"', detail)
        self.assertIn("-u CLAUDE_CODE_OAUTH_TOKEN claude auth login", detail)
