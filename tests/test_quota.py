"""Plan limits come from the newest Codex rollout that reported them."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent import ClaudeHarness

from delegate import quota
from delegate.harnesses import ADAPTERS


def event(used: object, minutes: int = 10080, at: str = "2026-12-11T12:00:00Z") -> str:
    limits = {"primary": {"used_percent": used, "window_minutes": minutes, "resets_at": 1797557833}, "secondary": None}
    return json.dumps({"timestamp": at, "type": "event_msg", "payload": {"type": "token_count", "rate_limits": limits}})


class Quota(unittest.TestCase):
    def rollout(self, day: str, name: str, *lines: str) -> Path:
        directory = Path(os.environ["CODEX_HOME"]) / "sessions" / day
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text("\n".join(lines) + "\n")
        return path

    def test_nothing_reported(self):
        self.assertEqual(quota.snapshot(), {})

    def test_latest_report_in_newest_rollout_wins(self):
        self.rollout("2026/12/10", "rollout-a.jsonl", event(10, at="2026-12-10T12:00:00Z"))
        self.rollout(
            "2026/12/11",
            "rollout-b.jsonl",
            event(16, at="2026-12-11T11:00:00Z"),
            "not json",
            event(18, 300),
            '{"payload":{"rate_limits":null}}',
        )
        found = quota.snapshot()["codex"]
        self.assertEqual(found["windows"], [{"label": "5 h", "used": 18.0, "resets_at": 1797557833}])

    def test_week_label_and_torn_tail(self):
        self.rollout("2026/12/11", "rollout-c.jsonl", event(40), event(41)[:30])
        self.assertEqual(quota.snapshot()["codex"]["windows"][0]["label"], "weekly")
        self.assertEqual(quota.snapshot()["codex"]["windows"][0]["used"], 40.0)

    def test_resumed_older_name_and_unrelated_appends(self):
        old = self.rollout("2026/12/10", "rollout-a.jsonl", event(70, at="2026-12-12T12:00:00Z"))
        self.rollout("2026/12/11", "rollout-z.jsonl", event(10))
        before = quota.snapshot().get("codex")
        if before is None:
            raise AssertionError
        with old.open("a") as stream:
            stream.write('{"timestamp":"2026-12-13T12:00:00Z","payload":{}}\n')
        os.utime(old, (2000000000, 2000000000))
        self.assertEqual(quota.snapshot().get("codex"), before)
        self.assertEqual(before["windows"][0]["used"], 70)
        self.assertEqual(before["at"], 1797076800)

    def test_event_time_wins_over_line_order_and_invalid_times(self):
        self.rollout(
            "2026/12/11", "rollout-a.jsonl", event(70, at="2026-12-12T12:00:00Z"), event(10), event(90, at="invalid"), event(99, at="")
        )
        self.assertEqual((quota.snapshot().get("codex") or {})["windows"][0]["used"], 70)

    def test_invalid_windows_disappear_without_losing_valid_secondary(self):
        for bad in (True, -1, float("nan"), float("inf"), "40"):
            with self.subTest(bad=bad):
                raw = json.loads(event(bad))
                raw["payload"]["rate_limits"]["secondary"] = {"used_percent": 0, "window_minutes": 60}
                self.rollout("2026/12/11", "rollout-invalid.jsonl", json.dumps(raw))
                self.assertEqual(quota.snapshot()["codex"]["windows"], [{"label": "1 h", "used": 0, "resets_at": None}])

    def test_custom_home_and_unsupported_harness(self):

        custom = Path(os.environ["CODEX_HOME"]) / "custom"
        with patch.dict(os.environ, CODEX_HOME=str(custom)):
            self.rollout("2026/12/11", "rollout-custom.jsonl", event(24))
            with patch.dict(ADAPTERS, {"other": ADAPTERS["claude"]}, clear=True):
                self.assertEqual(quota.snapshot(), {})
            self.assertEqual(ClaudeHarness(env={}).quota(os.environ, 3), ())
            self.assertEqual(ClaudeHarness(env={}).turns(custom / "missing"), ())
            self.assertEqual(quota.snapshot()["codex"]["windows"][0]["used"], 24)
