"""Snapshot contract over synthetic records only."""

import io
import json
import unittest
from unittest.mock import patch

import hermetic  # noqa: F401
from sessions import session_record

from delegate import feed
from delegate.__main__ import main
from delegate.registry import Registry


class Feed(unittest.TestCase):
    def test_all_owners_shape_publication_redaction_and_no_writes(self):
        for n in range(559):
            directory = Registry(f"owner{n % 2}").path(f"s{n:03}")
            directory.mkdir(parents=True)
            raw = session_record(
                session_id=directory.name,
                parent_id=directory.parent.name,
                host="Claude",
                title="x" * 130 + " API_KEY=synthetic-private-value",
                owner="Owner\nlabel",
                state="running" if n == 0 else "failed" if n == 1 else "done",
                harness="codex",
                model="sol",
                created_at=n,
                updated_at=n,
                delivered=False,
                summary={"text": "private answer"},
            )
            (directory / "state.json").write_text(json.dumps(raw))
            if n and n != 3:
                (directory / "result.json").write_text(json.dumps(raw))
        directory = Registry("owner0").path("broken")
        directory.mkdir()
        (directory / "state.json").write_text("{")
        legacy = Registry("owner0").path("legacy")
        legacy.mkdir()
        for name in ("state.json", "result.json"):
            (legacy / name).write_text('{"session_id":"legacy","state":"done","summary":{"text":"legacy answer"}}')
        invalid = Registry("owner0").path("invalid")
        invalid.mkdir()
        for name in ("state.json", "result.json"):
            (invalid / name).write_text(json.dumps(session_record(raw, session_id="invalid", title=42)))
        root = Registry().root
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
        with (
            patch.object(Registry, "put", side_effect=AssertionError("write")),
            patch.object(Registry, "lock", side_effect=AssertionError("lock")),
            patch("delegate.registry.observation", return_value="matching"),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            self.assertEqual(main(["feed", "snapshot"]), 0)
        text = out.getvalue()
        snap = json.loads(text)
        self.assertEqual(text.count("\n"), 1)
        self.assertEqual(set(snap), {"type", "seq", "now", "rows", "corrupt"})
        self.assertEqual(snap["corrupt"], [{"session_id": name, "error": "invalid_record"} for name in ("broken", "invalid")])
        self.assertEqual([r["session_id"] for r in snap["rows"]], [f"s{n:03}" for n in reversed(range(559))])
        row = snap["rows"][-1]
        keys = (
            "session_id parent_id host owner_label title state phase harness model actual_model requested "
            "created_at started_at ended_at updated_at stop_requested delivered stuck resumable tokens "
            "usage_incomplete cost_usd cost_source problems verification_text section failed issues"
        )
        self.assertEqual(set(row), set(keys.split()))
        self.assertEqual([r["state"] for r in snap["rows"][-3:]], ["done", "failed", "running"])
        self.assertEqual(snap["rows"][-4]["state"], "unknown")  # unpublished done is never completion
        self.assertIsNone(row["cost_usd"])
        self.assertEqual(row["cost_source"], "unknown")
        self.assertEqual(row["tokens"], dict.fromkeys(("in", "cached", "out", "reasoning")))
        self.assertNotIn("synthetic", text)
        self.assertNotIn("private answer", text)
        self.assertLessEqual(len(row["title"]), 160)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()})
        with patch("delegate.registry.observation", return_value="gone"):
            self.assertEqual(json.loads(json.dumps(feed.snapshot()))["rows"][-1]["state"], "unknown")

    def test_attention_age_and_snapshot_detail(self):
        now = 1800000000
        for state in ("done", "failed", "interrupted", "stopped", "running", "queued"):
            for age in (86399, 86400, 86401):
                with self.subTest(state=state, age=age):
                    raw = session_record(
                        parent_id="parent",
                        session_dir=str(Registry("parent").path("synthetic")),
                        harness="codex",
                        state=state,
                        problems=["recorded problem"],
                        created_at=now - 90000,
                        started_at=now - 89000,
                        ended_at=now - age,
                        updated_at=now,
                        requested="sol",
                        tokens={"in": 84000, "cached": 80000, "out": 12300, "reasoning": 1000},
                    )
                    result = feed.row(raw, now)
                    active = state in {"running", "queued"}
                    self.assertEqual(result["section"], "ACTIVE" if active else "NEEDS ATTENTION" if age < 86400 else "RECENT")
                    self.assertEqual(result["failed"], state in {"failed", "interrupted", "stopped"})
                    self.assertEqual(result["issues"], state == "done")
                    self.assertEqual(result["tokens"], {"in": 84000, "cached": 80000, "out": 12300, "reasoning": 1000})
                    self.assertEqual(result["requested"], "sol")

    def test_clean_completion_and_rejected_verification(self):
        raw = session_record(parent_id="parent", state="done", ended_at=100, problems=[])
        self.assertEqual(feed.row(raw, 101)["section"], "RECENT")
        with patch("delegate.feed.verification_text", return_value="rejected"):
            self.assertEqual(feed.row(raw, 101)["section"], "NEEDS ATTENTION")
            self.assertEqual(feed.row(raw, 86500)["section"], "RECENT")
