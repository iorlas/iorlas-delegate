"""Snapshot contract over isolated records and a sanitized real snapshot."""

import io
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import cast
from unittest.mock import patch

import hermetic  # noqa: F401
from sessions import session_record

from delegate import feed, quota
from delegate.__main__ import main
from delegate.console import activity_summary
from delegate.process import invoke
from delegate.records import Reading, Record, Window
from delegate.registry import Registry


class Feed(unittest.TestCase):
    def test_all_owners_shape_publication_redaction_and_no_writes(self):
        for n in range(560):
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
            patch("socket.socket.connect", side_effect=AssertionError("network")),
            patch.object(Registry, "put", side_effect=AssertionError("write")),
            patch.object(Registry, "lock", side_effect=AssertionError("lock")),
            patch("delegate.registry.observation", return_value="matching"),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            self.assertEqual(main(["feed", "snapshot"]), 0)
        # Measure production execution without coverage; best of three limits scheduler noise.
        probe = """import json, time
from unittest.mock import patch
from delegate import feed
with patch('delegate.registry.observation', return_value='matching'), patch('socket.socket.connect', side_effect=AssertionError('network')):
    samples = []
    for _ in range(3):
        start = time.perf_counter()
        snapshot = feed.snapshot()
        json.dumps(snapshot)
        samples.append(time.perf_counter() - start)
    seconds = min(samples)
print(json.dumps({'seconds': seconds, 'rows': len(snapshot['rows'])}))
"""
        probe_env = dict(os.environ, PYTHONPATH=str(Path(feed.__file__).parents[1]))
        for key in ("COVERAGE_PROCESS_START", "COVERAGE_PROCESS_CONFIG"):
            probe_env.pop(key, None)
        timed = invoke(
            subprocess.run,
            [sys.executable, "-c", probe],
            env=probe_env,
            capture_output=True,
            text=True,
            check=True,
            timeout=120,
        )
        measured = json.loads(timed.stdout)
        self.assertEqual(measured["rows"], 560)
        self.assertLess(measured["seconds"], 0.5)
        text = out.getvalue()
        snap = json.loads(text)
        self.assertEqual(text.count("\n"), 1)
        self.assertEqual(set(snap), {"type", "seq", "now", "rows", "limits", "corrupt"})
        self.assertEqual(snap["limits"], [])
        self.assertEqual(snap["corrupt"], [{"session_id": name, "error": "invalid_record"} for name in ("broken", "invalid")])
        self.assertEqual([r["session_id"] for r in snap["rows"]], [f"s{n:03}" for n in reversed(range(560))])
        row = snap["rows"][-1]
        keys = (
            "session_id parent_id host owner_label title state phase harness model actual_model requested "
            "created_at started_at ended_at updated_at stop_requested delivered stuck resumable tokens "
            "usage_incomplete cost_usd cost_source problems verification_text section failed issues "
            "last_activity_at waiting_on current current_since attempts reason"
        )
        self.assertEqual(set(row), set(keys.split()))
        self.assertEqual([r["state"] for r in snap["rows"][-3:]], ["done", "failed", "running"])
        self.assertEqual(snap["rows"][-4]["state"], "unknown")  # unpublished done is never completion
        self.assertIsNone(row["cost_usd"])
        self.assertEqual(row["cost_source"], "unknown")
        self.assertEqual(row["tokens"], dict.fromkeys(("in", "cached", "out", "reasoning", "fresh", "new")))
        self.assertNotIn("synthetic", text)
        self.assertNotIn("private answer", text)
        self.assertLessEqual(len(row["title"]), 160)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()})
        with patch("delegate.registry.observation", return_value="gone"):
            self.assertEqual(json.loads(json.dumps(feed.snapshot()))["rows"][-1]["state"], "unknown")

    def test_attention_age_and_snapshot_detail(self):
        now = 1800000000
        for state in ("done", "failed", "interrupted", "stopped", "unknown", "running", "queued"):
            for age in (7199, 7200, 7201, 86401):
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
                    with patch("delegate.feed.is_stuck", return_value=False):
                        result = feed.row(raw, now)
                    active = state in {"running", "queued"}
                    attention = state in {"failed", "interrupted", "unknown"}
                    self.assertEqual(result["section"], "ACTIVE" if active else "NEEDS ATTENTION" if attention else "RECENT")
                    self.assertEqual(result["failed"], state in {"failed", "interrupted", "unknown"})
                    self.assertEqual(result["issues"], state == "done")
                    self.assertEqual(
                        result["tokens"], {"in": 84000, "cached": 80000, "out": 12300, "reasoning": 1000, "fresh": 4000, "new": 16300}
                    )
                    self.assertEqual(result["requested"], "sol")

    def test_clean_completion_and_rejected_verification(self):
        raw = session_record(parent_id="parent", state="done", ended_at=100, problems=[])
        self.assertEqual(feed.row(raw, 101)["section"], "RECENT")
        with patch("delegate.feed.verification_text", return_value="rejected"):
            self.assertEqual(feed.row(raw, 101)["section"], "NEEDS ATTENTION")
            self.assertEqual(feed.row(raw, 86500)["section"], "NEEDS ATTENTION")

    def test_live_waits_tail_cache_stuck_and_missing_log(self):
        now = time.time()
        directory = Registry("activity").path("live")
        directory.mkdir(parents=True)
        raw = session_record(
            session_id="live",
            parent_id="activity",
            session_dir=str(directory),
            state="running",
            harness="codex",
            created_at=now - 1000,
            started_at=now - 900,
        )
        missing = feed.row(raw, now)
        self.assertIsNone(missing["waiting_on"])
        self.assertIsNone(missing["current"])
        self.assertIsNone(missing["current_since"])
        self.assertEqual(missing["attempts"], 0)
        self.assertEqual(missing["last_activity_at"], now - 900)
        self.assertTrue(missing["stuck"])
        self.assertEqual(missing["section"], "NEEDS ATTENTION")
        path = directory / "activity.jsonl"

        for kind, wait in (("think", None), ("command", "command"), ("tool", "tool"), ("message", None)):
            with self.subTest(kind=kind):
                event = {
                    "k": kind,
                    "s": "running",
                    "id": "a",
                    "at": now - 20,
                    "t": "synthetic body" if kind != "command" else "pytest\n--token=synthetic-value " + "x" * 140,
                    "n": "read_file",
                }
                path.write_text("x" * 70000 + "\n" + json.dumps(event) + "\n")
                os.utime(path, (now - 20, now - 20))
                activity_summary.cache_clear()
                result = feed.row(raw, now)
                self.assertEqual(result["last_activity_at"], now - 20)
                self.assertEqual(result["waiting_on"], wait)
                self.assertEqual(result["current_since"], now - 20 if wait else None)
                self.assertNotIn("synthetic", json.dumps(result))
                self.assertNotIn("\n", str(result["current"] or ""))
                self.assertLessEqual(len(str(result["current"] or "")), 120)
                self.assertEqual(result["current"], "read_file" if kind == "tool" else result["current"])
                hits = activity_summary.cache_info().hits
                feed.row(raw, now)
                self.assertEqual(activity_summary.cache_info().hits, hits + 1)
        raw["liveness"]["state"] = "done"
        with patch("delegate.console.activity_summary", side_effect=AssertionError("history log read")):
            self.assertNotIn("waiting_on", feed.row(raw, now))

    def test_command_start_survives_later_activity_and_attempts(self):
        directory = Registry("activity").path("start")
        directory.mkdir(parents=True)
        raw = session_record(
            session_dir=str(directory),
            parent_id="activity",
            state="running",
            started_at=100,
            harness="codex",
            attempts=[session_record(state="failed"), session_record(state="done")],
        )
        path = directory / "activity.jsonl"
        path.write_text(
            "\n".join(
                json.dumps(event)
                for event in [
                    {"k": "command", "s": "running", "id": "a", "at": 110, "t": "pytest tests/"},
                    {"k": "message", "at": 190, "t": "working"},
                ]
            )
            + "\n"
        )
        result = feed.row(raw, 200)
        self.assertEqual(result["current_since"], 110)
        self.assertEqual(result["last_activity_at"], 190)
        self.assertEqual(result["attempts"], 2)
        path.write_text(path.read_text() + json.dumps({"k": "command", "s": "done", "id": "a", "at": 110, "d": 90000}) + "\n")
        self.assertIsNone(feed.row(raw, 201)["current_since"])
        path.write_text(json.dumps({"k": "tool", "s": "running", "id": "b", "n": "read_file"}) + "\n")
        self.assertIsNone(feed.row(raw, 201)["current_since"])
        for state in ("queued", "done", "failed"):
            raw["liveness"]["state"] = state
            with patch("delegate.console.activity_summary", side_effect=AssertionError("inactive log read")):
                self.assertNotIn("current_since", feed.row(raw, 201))

    def test_limits_shared_reading_pace_and_missing_values(self):
        now = 1800000000
        window: Window = {"name": "primary", "used": 40, "resets_at": now + 9000, "window_minutes": 300}
        reading: Reading = {"at": now, "reached": None, "windows": [window]}
        with (
            patch("delegate.quota.snapshot", return_value={"codex": reading}) as shared,
            patch("delegate.feed.time.time", return_value=now),
            patch("socket.socket.connect", side_effect=AssertionError("network")),
        ):
            limit = cast(list[Record], feed.snapshot()["limits"])[0]
            shared.assert_called_once_with()
            self.assertEqual(
                limit,
                {
                    "name": "primary",
                    "used_pct": 40,
                    "window_minutes": 300,
                    "resets_at": now + 9000,
                    "source": "codex",
                    "at": now,
                    "pace": "watch",
                    "projected_pct": 80,
                    "fresh": True,
                    "age": 0,
                },
            )
            for used, health, projected in ((39, "healthy", 78), (50, "watch", 100), (51, "will-run-out", 102)):
                window["used"] = used
                result = cast(list[Record], feed.snapshot()["limits"])[0]
                self.assertEqual((result["pace"], result["projected_pct"]), (health, projected))
            reading["at"] = now - 300
            stale = cast(list[Record], feed.snapshot()["limits"])[0]
            self.assertTrue(not stale["fresh"])
            self.assertEqual(stale["pace"], "will-run-out")
            self.assertEqual(stale["projected_pct"], 102)
            self.assertEqual(stale["age"], 300)
            reading["at"] = now
            window["resets_at"] = None
            unknown = cast(list[Record], feed.snapshot()["limits"])[0]
            self.assertIsNone(unknown["resets_at"])
            self.assertIsNone(unknown["projected_pct"])
            self.assertEqual(unknown["pace"], "unknown")
            with patch.object(quota, "pace", return_value="gathering pace") as pace:
                self.assertEqual(cast(list[Record], feed.snapshot()["limits"])[0]["pace"], "gathering pace")
                pace.assert_called_once_with(window, now, now)

    def test_limits_local_telemetry_preserves_every_window(self):
        now = time.time()
        directory = Path(os.environ["CODEX_HOME"]) / "sessions/2026/12/19"
        directory.mkdir(parents=True)
        event = {
            "type": "event_msg",
            "timestamp": "2026-12-19T12:00:00Z",
            "payload": {
                "type": "token_count",
                "rate_limits": {
                    "primary": {"used_percent": 62, "window_minutes": 300, "resets_at": now + 3600},
                    "secondary": {"used_percent": 18, "window_minutes": 10080},
                },
            },
        }
        (directory / "rollout-limits.jsonl").write_text(json.dumps(event) + "\n")
        with patch("socket.socket.connect", side_effect=AssertionError("network")):
            limits = cast(list[Record], feed.snapshot()["limits"])
        self.assertEqual([limit["name"] for limit in limits], ["primary", "secondary"])
        self.assertEqual([limit["used_pct"] for limit in limits], [62, 18])
        self.assertIsNone(limits[1]["resets_at"])

    def test_real_fixture_projection_and_token_unknowns(self):
        fixture = json.loads((Path(__file__).parent / "fixtures/pane.json").read_text())
        failed = []
        for row in fixture["rows"]:
            raw = session_record(parent_id=row["parent_id"], state=row["state"], tokens=row["tokens"])
            projected = feed.row(raw, fixture["now"])
            self.assertEqual(projected["tokens"], row["tokens"])
            self.assertEqual(projected["section"], row["section"])
            if row["state"] == "failed":
                failed.append(row)
                self.assertEqual(projected["section"], "NEEDS ATTENTION")
        self.assertEqual(len(failed), 4)
        limit = fixture["limits"][0]
        window: Window = {
            "name": limit["name"],
            "used": limit["used_pct"],
            "window_minutes": limit["window_minutes"],
            "resets_at": limit["resets_at"],
        }
        reading: Reading = {"at": limit["at"], "reached": None, "windows": [window]}
        with patch.object(quota, "snapshot", return_value={limit["source"]: reading}):
            self.assertEqual(feed.limits(fixture["now"]), fixture["limits"])
        self.assertEqual(limit["pace"], "will-run-out")
        self.assertFalse(limit["fresh"])
        self.assertGreater(limit["projected_pct"], 100)
        for incoming, cached, output, fresh, new in [(None, 10, 20, None, None), (10, 20, 3, 0, 3), (10, None, None, 10, 10)]:
            raw = session_record(
                parent_id="p",
                state="failed",
                reason="launch failed\n" + "x" * 200,
                tokens={"in": incoming, "cached": cached, "out": output},
            )
            result = feed.row(raw, 1000)
            amounts, reason = cast(Record, result["tokens"]), cast(str, result["reason"])
            self.assertEqual((amounts["fresh"], amounts["new"]), (fresh, new))
            self.assertTrue(reason.startswith("launch failed"))
            self.assertLessEqual(len(reason), 160)
            self.assertNotIn("\n", reason)

    def test_freshness_scales_with_window(self):
        for minutes, threshold in [(60, 300), (300, 300), (1440, 864), (10080, 3600)]:
            window: Window = {"name": "primary", "used": 40, "window_minutes": minutes, "resets_at": 999999}
            self.assertTrue(quota.fresh(window, 100, 100 + threshold - 1))
            self.assertFalse(quota.fresh(window, 100, 100 + threshold))
            self.assertFalse(quota.fresh(window, 100, 99))
