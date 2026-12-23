"""Owner warnings exclude parent collection and orchestration spend advice."""

import json
from pathlib import Path

import hermetic  # noqa: F401
from feed_fixture import FeedFixture

from delegate import feed


class OwnerVerdict(FeedFixture):
    def test_frozen_completed_workers_with_spend_flags_need_no_owner_action(self):
        snapshot = json.loads((Path(__file__).parent / "fixtures/pane-regression.json").read_text())
        rows = snapshot["rows"]
        for row, harness in zip(rows[:2], ("claude", "codex"), strict=True):
            row.update(harness=harness, delivered=False, commands={"total": 100, "failed": 17})
            row["tokens"].update({"in": 2000000, "cached": 1760000, "fresh": 240000, "out": 14000})
        projected = json.loads(json.dumps(feed.project(rows, [], snapshot["now"])))
        verdict = projected["verdict"]
        self.assertEqual(verdict["level"], "clear")
        self.assertEqual(verdict["reasons"], [])
        self.assertNotIn("not read", json.dumps(projected["rows"]))
        self.assertNotIn("not read", json.dumps(verdict))
        for lane in projected["spend"]["harnesses"]:
            self.assertNotIn("; fix the brief", lane["reason"])
            self.assertNotIn("; resume the workstream", lane["reason"])
        self.assertTrue(any(lane["level"] for lane in projected["spend"]["harnesses"]))
