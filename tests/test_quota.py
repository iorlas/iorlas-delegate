"""Plan limits come from the newest Codex rollout that reported them."""

import json
import os
import unittest
from pathlib import Path

import hermetic  # noqa: F401

from delegate import quota


def event(used: float, minutes: int = 10080) -> str:
    limits = {"primary": {"used_percent": used, "window_minutes": minutes, "resets_at": 1797557833}, "secondary": None}
    return json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": limits}})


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
        self.rollout("2026/12/10", "rollout-a.jsonl", event(10))
        self.rollout("2026/12/11", "rollout-b.jsonl", event(16), "not json", event(18, 300), '{"payload":{"rate_limits":null}}')
        found = quota.snapshot()["codex"]
        self.assertEqual(found["windows"], [{"label": "5 h", "used": 18.0, "resets_at": 1797557833}])

    def test_week_label_and_torn_tail(self):
        self.rollout("2026/12/11", "rollout-c.jsonl", event(40), event(41)[:30])
        self.assertEqual(quota.snapshot()["codex"]["windows"][0]["label"], "weekly")
        self.assertEqual(quota.snapshot()["codex"]["windows"][0]["used"], 40.0)
