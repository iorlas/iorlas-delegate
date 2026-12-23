"""Fixed-clock expiry of pane attention and human-readable limit ages."""

import json
import unittest
from pathlib import Path
from typing import override

import hermetic  # noqa: F401

from delegate import feed


class FeedAge(unittest.TestCase):
    @override
    def setUp(self):
        self.fixture = json.loads((Path(__file__).parent / "fixtures/pane.json").read_text())
        self.now = self.fixture["now"]
        self.base = {
            **self.fixture["rows"][0],
            "state": "done",
            "failed": False,
            "delivered": True,
            "stuck": False,
            "verification_text": "",
            "commands": None,
        }

    def test_attention_expires_after_72h_but_active_rows_and_acknowledgements_still_work(self):
        for age in (86401, 172800, 259200, 259201, 345600):
            for state in ("failed", "done"):
                with self.subTest(age=age, state=state):
                    rows = [
                        dict(
                            self.base,
                            session_id=f"f{i}",
                            harness="grok",
                            state=state,
                            failed=state == "failed",
                            delivered=False,
                            created_at=self.now - age - i * 10 - 3,
                            started_at=self.now - age - i * 10 - 3,
                            ended_at=self.now - age - i * 10,
                            updated_at=self.now,
                            tokens={"in": None, "out": 0},
                        )
                        for i in range(3)
                    ]
                    result = json.loads(json.dumps(feed.project(rows, [], self.now, since=self.now - 604800)))
                    fresh = age <= 259200
                    self.assertEqual(rows[0]["section"], ("Needs you" if state == "failed" else "Since you left") if fresh else "Earlier")
                    self.assertEqual(
                        result["licences"][0]["streak"], sum(age + i * 10 <= 259200 for i in range(3)) if state == "failed" else 0
                    )
                    self.assertEqual(result["verdict"]["level"] in {"watch", "problem"}, fresh and state == "failed")
                    if fresh and state == "failed":
                        self.assertIn(f"last {feed.duration(age)} ago", result["verdict"]["headline"])
                    acknowledged = json.loads(
                        json.dumps(feed.project(rows, [], self.now, ack=frozenset(str(r["session_id"]) for r in rows)))
                    )
                    self.assertEqual(acknowledged["verdict"]["reasons"], [])
                    self.assertEqual(acknowledged["licences"][0]["streak"], 0)
        for changes in (
            {"ended_at": None, "updated_at": self.now - 345600},
            {"state": "done", "verification_text": "rejected", "ended_at": self.now - 345600},
        ):
            old = dict(self.base, failed=True, **changes)
            result = json.loads(json.dumps(feed.project([old], [], self.now)))
            self.assertEqual(old["section"], "Earlier")
            self.assertEqual(result["verdict"]["reasons"], [])
        live = dict(self.base, state="running", ended_at=None, updated_at=self.now - 345600, stuck=True)
        feed.project([live], [], self.now)
        self.assertEqual(live["section"], "Needs you")

    def test_limit_detail_uses_days_and_remaining_hours(self):
        for seconds, expected in ((-1, "0m"), (59, "0m"), (3600, "1h"), (86400, "1d"), (406800, "4d 17h"), (154800, "1d 19h")):
            self.assertEqual(feed.limit_duration(seconds), expected)
        window = {**self.fixture["limits"][0], "resets_at": self.now + 406800, "age": 86400}
        text = feed.window_text(window, self.now)
        self.assertIn("resets in 4d 17h", text)
        self.assertIn("read 1d ago", text)
