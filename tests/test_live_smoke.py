"""Pure live-smoke checks: no subprocesses, owner state or model calls."""

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import hermetic  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("live_smoke", ROOT / "dev/live_smoke.py")
smoke = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
sys.modules["live_smoke"] = smoke
spec.loader.exec_module(smoke)  # type: ignore[union-attr]


class Headlines(unittest.TestCase):
    def test_live_and_terminal_shapes(self):
        for glyph, detail, elapsed in (("⏳", "launching", "0s"), ("▶", "💭 thinking", "2m"), ("✅", "done", "1h05m")):
            with self.subTest(glyph=glyph):
                self.assertTrue(smoke.headline_matches(f"{glyph} 🔭 live smoke · {detail} · {elapsed} · haiku", "haiku"))
        message = "✅ 🔭 live smoke · done · 5s · 1 cmds · 3k in/4 out · luna ┃ → ok"
        self.assertTrue(smoke.headline_matches(message, "luna"))

    def test_malformed_or_wrong_worker_headlines(self):
        good = "✅ 🔭 live smoke · done · 5s · haiku"
        for message in (
            None,
            "",
            good.replace("✅", "done"),
            good.replace("🔭", "🔨"),
            good.replace("5s", "soon"),
            good.replace("haiku", "opus"),
            good.replace(" · done", ""),
            good + "\nextra",
            good + "\r",
            good + "x" * 300,
        ):
            with self.subTest(message=message):
                self.assertFalse(smoke.headline_matches(message, "haiku"))


class Verdicts(unittest.TestCase):
    def task(self, answer: str = "ok", status: str = "completed", error: bool = False) -> dict[str, object]:
        return {
            "status": status,
            "statusMessage": "✅ 🔭 live smoke · done · 5s · haiku",
            "result": {
                "isError": error,
                "content": [{"type": "text", "text": f"session diagnostics\n{answer}\nno transcript: unavailable"}],
            },
        }

    def test_nonempty_success_and_tool_errors(self):
        self.assertEqual(smoke.task_verdict(self.task(), "haiku"), "PASS")
        self.assertEqual(smoke.task_verdict(self.task(error=True), "haiku"), "worker error")
        for status in ("working", "cancelled", "failed"):
            self.assertEqual(smoke.task_verdict(self.task(status=status), "haiku"), "task not completed")

    def test_diagnostics_alone_do_not_count_as_answer(self):
        for answer in ("", " \t"):
            self.assertEqual(smoke.task_verdict(self.task(answer=answer), "haiku"), "empty answer")
        task = self.task()
        task["result"] = {"isError": False, "content": [{"type": "text", "text": "session diagnostics\nfull record: transcript.jsonl"}]}
        self.assertEqual(smoke.task_verdict(task, "haiku"), "empty answer")
        task["statusMessage"] = "done"
        self.assertEqual(smoke.task_verdict(task, "haiku"), "invalid headline")

    def test_zero_workers_and_any_attempted_failure_fail(self):
        passed = smoke.Row("claude", "haiku", "completed", 1.25, "PASS")
        skipped = smoke.Row("codex", "luna", "SKIPPED", 0, "login unavailable")
        failed = smoke.Row("codex", "luna", "completed", 2, "worker error")
        self.assertFalse(smoke.passed([]))
        self.assertFalse(smoke.passed([skipped]))
        self.assertFalse(smoke.passed([smoke.Row("server", "-", "completed", 0, "PASS")]))
        self.assertFalse(smoke.passed([passed, skipped]))  # a required harness that did not run is a failure
        self.assertTrue(smoke.passed([passed, passed._replace(harness="codex", model="luna")]))
        self.assertFalse(smoke.passed([passed, failed]))
        self.assertFalse(smoke.passed([passed, smoke.Row("server", "-", "FAILED", 0, "cleanup failed")]))

    def test_table_contains_only_supplied_names_and_verdicts(self):
        rows = [smoke.Row("claude", "haiku", "completed", 1.25, "PASS"), smoke.Row("codex", "luna", "SKIPPED", 0, "CLI unavailable")]
        rendered = smoke.table(rows)
        self.assertEqual(
            [line.split() for line in rendered.splitlines()],
            [
                ["harness", "model", "state", "seconds", "verdict"],
                ["claude", "haiku", "completed", "1.2", "PASS"],
                ["codex", "luna", "SKIPPED", "0.0", "CLI", "unavailable"],
            ],
        )


class Models(unittest.TestCase):
    def test_server_accepts_three_tools_and_lists_models(self):
        client = Mock()
        client.call.side_effect = [{"serverInfo": {"name": "delegate"}}, {"tools": [{"name": name} for name in ("run", "list", "stop")]}]
        client.tool.return_value = {"isError": False, "content": [{"type": "text", "text": "catalog"}]}
        with patch.object(smoke, "candidates", return_value=()):
            self.assertEqual(smoke.check_server(client), [])
        client.tool.assert_called_once_with("list", {"scope": "models"})

    def test_catalog_low_tier_is_the_source(self):
        self.assertEqual(smoke.candidates(), [("claude", "haiku"), ("codex", "luna")])

    def test_listing_ready_is_exact_and_alias_specific(self):
        listing = "Models: sonnet = claude/sonnet (mid; ready); haiku = claude/haiku (low; not ready); luna = codex/luna (low; ready)"
        self.assertEqual(smoke.readiness(listing, "claude", "haiku"), (False, "readiness unavailable"))
        self.assertEqual(smoke.readiness(listing, "codex", "luna"), (True, "ready"))
        for status in ("ready", "ready; advisory"):
            self.assertEqual(smoke.readiness(f"Models: haiku = claude/model (low; {status})", "claude", "haiku"), (True, "ready"))
        self.assertEqual(
            smoke.readiness("Models: haiku = claude/model (unavailable; ready)", "claude", "haiku"), (False, "excluded by tiers")
        )

    def test_skip_reasons_do_not_echo_probe_data(self):
        for detail, expected in (
            ("authentication rejected SECRET_VALUE", "login unavailable"),
            ("unsupported version SECRET_VALUE", "CLI version unavailable"),
            ("CLI not found SECRET_VALUE", "CLI unavailable"),
            ("ANTHROPIC_BASE_URL=SECRET_VALUE", "environment unavailable"),
            ("SECRET_VALUE", "readiness unavailable"),
        ):
            ready, reason = smoke.readiness(f"Models: haiku = claude/model (low; {detail})", "claude", "haiku")
            self.assertFalse(ready)
            self.assertEqual(reason, expected)
            self.assertNotIn("SECRET_VALUE", smoke.table([smoke.Row("claude", "haiku", "SKIPPED", 0, reason)]))

    def test_missing_or_malformed_listing_fails_instead_of_skipping(self):
        for listing in ("Models: sonnet = claude/model (mid; ready)", "Models: haiku = claude/model (ready)"):
            with self.assertRaises(smoke.CheckFailed):
                smoke.readiness(listing, "claude", "haiku")
