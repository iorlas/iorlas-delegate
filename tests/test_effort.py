"""Role effort follows the model's cached capabilities at each launch."""

import json
import os
import unittest
from pathlib import Path

import hermetic  # noqa: F401
from sessions import session_record

from delegate import policy, worker
from delegate.registry import Request
from delegate.worker import agent


class Effort(unittest.TestCase):
    def test_launch_uses_cached_levels_without_changing_role_effort(self):
        cache = Path(os.environ["CODEX_HOME"]) / "models_cache.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        request = Request("codex", "fixture", "high", str(Path.home()), "brief", role="think")
        harness = agent.CodexHarness(env=dict(os.environ))
        self.addCleanup(harness.cleanup)
        for models, expected in (
            (list[dict[str, object]](), "high"),
            ([{"slug": "fixture"}], "high"),
            ([{"slug": "fixture", "supported_reasoning_levels": [{"effort": "low"}, {"effort": "medium"}]}], "medium"),
            (
                [
                    {
                        "slug": "fixture",
                        "supported_reasoning_levels": [
                            {"effort": "low"},
                            {"effort": "medium"},
                            {"effort": "high"},
                        ],
                    }
                ],
                "high",
            ),
        ):
            with self.subTest(models=models):
                cache.write_text(json.dumps({"models": models}))
                spec = worker.launch_spec(harness, request, session_record(attempt_id="fixture"), dict(os.environ), "/fake/codex", "task")
                self.assertIn(f'model_reasoning_effort="{expected}"', spec.argv)
                self.assertEqual(request.effort, "high")
                self.assertIn("developer_instructions=" + json.dumps(policy.brief_instruction(request.brief)), spec.argv)
        cache.unlink()
        self.assertEqual(worker.model_effort(harness, "fixture", "high"), "high")

    def test_nearest_level_ties_go_lower_and_vendor_levels_are_not_selected(self):
        cache = Path(os.environ["CODEX_HOME"]) / "models_cache.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        harness = agent.CodexHarness(env=dict(os.environ))
        self.addCleanup(harness.cleanup)
        for levels, effort, expected in (
            (("low", "high"), "medium", "low"),
            (("high",), "low", "high"),
            (("low", "medium", "ultra", "max", "persistent"), "high", "medium"),
        ):
            with self.subTest(levels=levels, effort=effort):
                cache.write_text(
                    json.dumps(
                        {
                            "models": [
                                {
                                    "slug": "fixture",
                                    "supported_reasoning_levels": [{"effort": level} for level in levels],
                                }
                            ]
                        }
                    )
                )
                self.assertEqual(worker.model_effort(harness, "fixture", effort), expected)
        cache.write_text(
            json.dumps(
                {
                    "models": [
                        {
                            "slug": "fixture",
                            "supported_reasoning_levels": [{"effort": "max"}],
                        }
                    ]
                }
            )
        )
        with self.assertRaisesRegex(ValueError, "no role effort level"):
            worker.model_effort(harness, "fixture", "high")
