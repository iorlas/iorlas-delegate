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
from feed_fixture import FeedFixture
from sessions import session_record

from delegate import feed, quota
from delegate.__main__ import main
from delegate.console import activity_summary
from delegate.feed_limits import supplied_limits
from delegate.process import invoke
from delegate.records import Reading, Record, Window
from delegate.registry import Registry
from delegate.spend import Metrics, cache_level, metrics, warm_sibling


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
        # CPU time measures feed work without charging other processes' scheduler delays.
        probe = """import cProfile, io, json, pstats, time
from unittest.mock import patch
from delegate import feed
from delegate.registry import Registry
with (
    patch('delegate.registry.observation', return_value='matching'),
    patch('socket.socket.connect', side_effect=AssertionError('network')),
    patch.object(Registry, 'put', side_effect=AssertionError('write')),
    patch.object(Registry, 'lock', side_effect=AssertionError('lock')),
):
    samples = []
    for _ in range(5):
        wall = time.perf_counter()
        cpu = time.process_time()
        snapshot = feed.snapshot()
        cpu = time.process_time() - cpu
        wall = time.perf_counter() - wall
        samples.append((cpu, wall))
    cpu, wall = min(samples)
    profile = cProfile.Profile()
    profile.runcall(feed.snapshot)
    report = io.StringIO()
    pstats.Stats(profile, stream=report).strip_dirs().sort_stats('cumulative').print_stats(8)
print(json.dumps({'cpu': cpu, 'wall': wall, 'rows': len(snapshot['rows']), 'profile': report.getvalue()}))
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
        print(f"560-session feed: CPU {measured['cpu']:.3f}s, wall {measured['wall']:.3f}s\n{measured['profile']}")
        self.assertLess(measured["cpu"], 0.5)
        text = out.getvalue()
        snap = json.loads(text)
        self.assertEqual(text.count("\n"), 1)
        self.assertEqual(
            set(snap),
            {
                "type",
                "seq",
                "now",
                "rows",
                "limits",
                "licences",
                "corrupt",
                "verdict",
                "blind",
                "expires_at",
                "spend",
                "activity",
                "session_usage",
            },
        )
        self.assertEqual(snap["limits"], [])
        self.assertEqual(snap["corrupt"], [{"session_id": name, "error": "invalid_record"} for name in ("broken", "invalid")])
        self.assertEqual({r["session_id"] for r in snap["rows"]}, {f"s{n:03}" for n in range(560)})
        row = next(r for r in snap["rows"] if r["session_id"] == "s000")
        keys = (
            "session_id parent_id host owner_label title state phase harness model actual_model requested "
            "created_at started_at ended_at updated_at stop_requested delivered stuck resumable tokens "
            "usage_incomplete cost_usd cost_source problems verification_text section failed issues "
            "last_activity_at waiting_on current current_since attempts reason alert"
        )
        self.assertEqual(set(row), set(keys.split()))
        self.assertEqual(
            next(r for r in snap["rows"] if r["session_id"] == "s003")["state"], "unknown"
        )  # unpublished done is never completion
        self.assertIsNone(row["cost_usd"])
        self.assertEqual(row["cost_source"], "unknown")
        self.assertEqual(row["tokens"], dict.fromkeys(("in", "cached", "out", "reasoning", "fresh", "new")))
        self.assertNotIn("synthetic", text)
        self.assertNotIn("private answer", text)
        self.assertLessEqual(len(row["title"]), 160)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()})
        with patch("delegate.registry.observation", return_value="gone"):
            self.assertEqual(
                next(r for r in json.loads(json.dumps(feed.snapshot()))["rows"] if r["session_id"] == "s000")["state"], "unknown"
            )

    def test_observation_rejects_escaping_file_symlinks_before_read(self):
        outside = Path.home() / "outside.json"
        outside.write_text(json.dumps(session_record(state="done")))
        for name in ("state.json", "result.json"):
            directory = Registry("owner").path(name.split(".")[0])
            directory.mkdir(parents=True)
            raw = session_record(session_id=directory.name, parent_id="owner", state="done")
            for file in ("state.json", "result.json"):
                if file == name:
                    (directory / file).symlink_to(outside)
                else:
                    (directory / file).write_text(json.dumps(raw))
        original = Path.read_text

        def read(path: Path, encoding: str | None = None, errors: str | None = None) -> str:
            self.assertNotEqual(path.resolve(), outside)
            return original(path, encoding=encoding, errors=errors)

        with patch.object(Path, "read_text", read), patch.object(quota, "snapshot", return_value={}):
            result = json.loads(json.dumps(feed.snapshot()))
        self.assertEqual(result["rows"], [])
        self.assertEqual([r["session_id"] for r in result["corrupt"]], ["result", "state"])
        with self.assertRaisesRegex(ValueError, "outside parent scope"):
            Registry("owner").scan([(Registry("owner"), outside.parent)])

    def test_attention_age_and_snapshot_detail(self):
        now = 1800000000
        for state in ("done", "failed", "interrupted", "stopped", "unknown", "running", "queued"):
            for age in (7199, 7200, 7201, 86401, 259200, 259201):
                with self.subTest(state=state, age=age):
                    raw = session_record(
                        session_id="synthetic",
                        delivered=True,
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
                    json.loads(json.dumps(feed.project([result], [], now)))
                    active = state in {"running", "queued"}
                    attention = state in {"failed", "interrupted", "unknown"} and age <= 259200
                    self.assertEqual(
                        result["section"],
                        "Needs you" if attention else "Working" if active else "Since you left" if age <= 86400 else "Earlier",
                    )
                    self.assertEqual(result["failed"], state in {"failed", "interrupted", "unknown"})
                    self.assertEqual(result["issues"], state == "done")
                    self.assertEqual(
                        result["tokens"], {"in": 84000, "cached": 80000, "out": 12300, "reasoning": 1000, "fresh": 4000, "new": 16300}
                    )
                    self.assertEqual(result["requested"], "sol")

    def test_clean_completion_and_rejected_verification(self):
        raw = session_record(session_id="done", parent_id="parent", state="done", delivered=True, ended_at=100, problems=[])
        self.assertEqual(json.loads(json.dumps(feed.project([feed.row(raw, 101)], [], 101)))["verdict"]["level"], "clear")
        with patch("delegate.feed.verification_text", return_value="rejected"):
            self.assertEqual(json.loads(json.dumps(feed.project([feed.row(raw, 101)], [], 101)))["verdict"]["level"], "problem")
            self.assertEqual(json.loads(json.dumps(feed.project([feed.row(raw, 86500)], [], 86500)))["verdict"]["level"], "problem")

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
        json.loads(json.dumps(feed.project([missing], [], now)))
        self.assertEqual(missing["section"], "Needs you")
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
            raw = session_record(**{k: row[k] for k in ("session_id", "parent_id", "state", "tokens", "ended_at", "created_at")})
            projected = feed.row(raw, fixture["now"])
            self.assertEqual(projected["tokens"], row["tokens"])
            json.loads(json.dumps(feed.project([projected], [], fixture["now"])))
            if row["state"] == "failed":
                failed.append(row)
                self.assertEqual(projected["section"], "Needs you")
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
            self.assertEqual(feed.limits(fixture["now"]), fixture["limits"][:1])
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

    def test_native_claude_merge_and_empty_usage(self):
        now = 1800000000
        window: Window = {"name": "primary", "used": 40, "resets_at": now + 9000, "window_minutes": 300}
        reading: Reading = {"at": now - 100, "reached": None, "windows": [window]}
        with patch.object(quota, "snapshot", return_value={"codex": reading}):
            empty = feed.limits(now, [])
            self.assertEqual([w["source"] for w in empty], ["codex"])
            merged = feed.limits(now, [f"claude:five_hour:60:{now + 9000}", f"claude:seven_day:20:{now + 302400}"])
            self.assertEqual(merged[:1], empty)
            five, week = merged[1:]
            self.assertEqual((five["source"], five["at"], five["window_minutes"]), ("claude", now, 300))
            self.assertEqual((five["pace"], five["projected_pct"], five["fresh"]), ("will-run-out", 120, True))
            self.assertEqual((week["window_minutes"], week["pace"], week["projected_pct"]), (10080, "healthy", 40))
        for value in [
            "claude:five_hour:nan:1800009000",
            "claude:seven_day:10:inf",
            "grok:five_hour:20:1800009000",
            "claude:spend_limit:0:1800009000",
            "claude:five_hour:101:1800009000",
            "bad",
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                supplied_limits([value], now)
        with patch.object(feed, "snapshot", return_value={}) as snapshot, patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(main(["feed", "snapshot", "--limit", f"claude:five_hour:60:{now + 9000}"]), 0)
            self.assertEqual(snapshot.call_args.args[2], [f"claude:five_hour:60:{now + 9000}"])

    def test_freshness_scales_with_window(self):
        for minutes, threshold in [(60, 300), (300, 300), (1440, 864), (10080, 3600)]:
            window: Window = {"name": "primary", "used": 40, "window_minutes": minutes, "resets_at": 999999}
            self.assertTrue(quota.fresh(window, 100, 100 + threshold - 1))
            self.assertFalse(quota.fresh(window, 100, 100 + threshold))
            self.assertFalse(quota.fresh(window, 100, 99))


class Verdict(FeedFixture):
    def test_real_fixture_verdict_is_reproducible(self):
        d = self.fixture
        result = json.loads(json.dumps(feed.project(d["rows"], d["limits"], d["now"])))
        self.assertEqual(result["verdict"], d["verdict"])
        self.assertEqual(result["verdict"]["level"], "problem")
        reasons = result["verdict"]["reasons"]
        self.assertEqual(
            [r["text"] for r in reasons],
            [
                "Grok: 3 failed starts · last 1d ago",
                "design: importance-based routing, free first: failed start",
            ],
        )
        self.assertEqual(sum(r["alert"]["level"] == "watch" for r in d["rows"]), 4)
        self.assertNotIn("All quiet", result["verdict"]["headline"])

    def test_capacity_streak_thresholds_order_stops_and_recency(self):
        for count in (1, 2, 3, 4):
            rows = [
                self.row(
                    session_id=f"f{i}",
                    harness="grok",
                    state="failed",
                    failed=True,
                    created_at=self.now - i * 10,
                    started_at=self.now - i * 10 - 3,
                    ended_at=self.now - i * 10,
                    tokens={"in": None, "out": 0},
                )
                for i in range(count)
            ]
            stopped = self.row(harness="grok", state="stopped", created_at=self.now)
            result = json.loads(json.dumps(feed.project([stopped, *reversed(rows)], [], self.now)))
            pill = result["licences"][0]
            self.assertEqual(pill["streak"], count)
            self.assertEqual(pill["level"], 2 if count >= 3 else 1)
            self.assertEqual(result["verdict"]["level"], "problem" if count >= 3 else "watch")
            self.assertIn(f"{count} failed starts", result["verdict"]["headline"])
            success = self.row(harness="grok", created_at=self.now)
            self.assertEqual(feed.capacity([success, *rows], [], self.now)[0]["streak"], 0)
            self.assertEqual(feed.capacity([{**r, "stop_requested": True} for r in rows], [], self.now)[0]["streak"], 0)
        self.assertEqual(len(feed.capacity([], [], self.now)), 5)
        rows = [
            self.row(harness=h, created_at=self.now - age) for h, age in [("zai", 1), ("deepseek", 604801), ("grok", 604801), ("pi", 1)]
        ]
        pills = feed.capacity(rows, [], self.now)
        self.assertEqual({p["source"] for p in pills}, {"codex", "claude", "glm", "grok", "deepseek"})
        self.assertTrue(all(p["hollow"] for p in pills))
        w = {**self.fixture["limits"][0], "source": "glm"}
        pills = feed.capacity(rows, [w], self.now)
        self.assertEqual((pills[0]["level"], pills[0]["stale"]), (2, True))
        self.assertEqual(pills[0]["text"], "🔴 GLM 76%")
        self.assertIn("resets in", str(pills[0]["detail"]))
        exhausted = {**w, "used_pct": 100, "pace": "exhausted now", "projected_pct": None}
        pill = feed.capacity(rows, [exhausted], self.now)[0]
        self.assertEqual(pill["level"], 2)
        self.assertEqual(pill["text"], "🔴 GLM 100%")

    def test_alert_boundaries(self):
        for field, thresholds in [
            ("started_at", [(1799, "good"), (1800, "watch"), (3599, "watch"), (3600, "problem")]),
            ("last_activity_at", [(179, "good"), (180, "watch"), (599, "watch")]),
        ]:
            for age, expected in thresholds:
                r = self.row(state="running", ended_at=None, **{field: self.now - age})
                self.assertEqual(feed.alert(r, self.now, frozenset())["level"], expected)
        for age, expected in [(599, "good"), (600, "watch"), (1799, "watch"), (1800, "problem")]:
            r = self.row(state="queued", created_at=self.now - age, started_at=None)
            self.assertEqual(feed.alert(r, self.now, frozenset())["level"], expected)
        r = self.row(state="running", stuck=True)
        self.assertEqual(feed.alert(r, self.now, frozenset({"sample"}))["level"], "problem")

    def test_failures_ack_stop_and_short_starts(self):
        for state in ["failed", "interrupted", "unknown"]:
            r = self.row(state=state, failed=True, ended_at=self.now - 90000, started_at=self.now - 90100)
            self.assertEqual(feed.alert(r, self.now, frozenset())["level"], "problem")
            self.assertEqual(feed.alert(r, self.now, frozenset({"sample"}))["level"], "good")
            self.assertEqual(feed.alert({**r, "stop_requested": True}, self.now, frozenset())["level"], "good")
        for seconds, incoming, expected in [(29, None, "watch"), (29, 0, "watch"), (30, 0, "problem"), (29, 1, "problem")]:
            r = self.row(
                state="failed", failed=True, started_at=self.now - seconds, ended_at=self.now, tokens={"in": incoming, "out": None}
            )
            self.assertEqual(feed.alert(r, self.now, frozenset())["level"], expected)
        r = self.row(verification_text="✗ rejected")
        self.assertEqual(feed.alert(r, self.now, frozenset())["level"], "problem")
        self.assertEqual(feed.alert(r, self.now, frozenset({"sample"}))["level"], "good")
        self.assertEqual(feed.alert(self.row(state="stopped", failed=True), self.now, frozenset())["level"], "good")

    def test_retries_same_title_and_parent_only_within_six_hours(self):
        for count, failures, expected in [
            (2, 0, "good"),
            (3, 0, "good"),
            (5, 0, "good"),
            (5, 1, "good"),
            (3, 2, "watch"),
            (5, 2, "problem"),
        ]:
            rows = [
                self.row(session_id=f"r{i}", title="task", failed=i < failures, state="failed" if i < failures else "done")
                for i in range(count)
            ]
            json.loads(json.dumps(feed.project(rows, [], self.now)))
            self.assertEqual(feed.signal(rows[-1])["level"], expected)
        rows = [
            self.row(session_id="a", title="task"),
            self.row(session_id="b", title="task"),
            self.row(session_id="c", title="task", parent_id="other"),
            self.row(session_id="d", title="task", created_at=self.now - 21601),
        ]
        json.loads(json.dumps(feed.project(rows, [], self.now)))
        self.assertTrue(all(feed.signal(r)["level"] == "good" for r in rows))

    def test_retry_interruptions_ack_and_owner_stops(self):
        for stopped, state, expected in [(False, "interrupted", "watch"), (True, "failed", "good"), (False, "unknown", "good")]:
            rows = [
                self.row(session_id=f"r{i}", title="task", state=state if i < 2 else "done", failed=i < 2, stop_requested=stopped)
                for i in range(3)
            ]
            feed.project(rows, [], self.now, ack=frozenset({"r0"}))
            self.assertEqual(feed.signal(next(r for r in rows if r["session_id"] == "r2"))["level"], expected)
            self.assertEqual(feed.signal(next(r for r in rows if r["session_id"] == "r0"))["level"], "good")

    def test_verdict_distinct_text_keeps_first_session_and_omits_headline(self):
        rows = [
            self.row(session_id=sid, title=title, failed=True, state="failed")
            for sid, title in [("a", "headline"), ("b", "repeat"), ("c", "repeat"), ("d", "last")]
        ]
        result = cast(Record, feed.project(rows, [], self.now)["verdict"])
        self.assertEqual(result["headline"], "headline: failed")
        self.assertEqual(result["reasons"], [{"text": "repeat: failed", "session_id": "b"}, {"text": "last: failed", "session_id": "d"}])

    def test_clear_working_idle_open_work_limits_and_reason_cap(self):
        rows = [self.row()]
        clear = json.loads(json.dumps(feed.project(rows, [], self.now)))["verdict"]
        self.assertEqual(clear["level"], "clear")
        self.assertTrue(clear["headline"].startswith("Idle "))
        working = json.loads(json.dumps(feed.project([self.row(state="running", ended_at=None)], [], self.now)))["verdict"]
        self.assertEqual(working["headline"], "1 working · all moving · longest 1m")
        self.assertEqual(working["level"], "working")
        watch = json.loads(json.dumps(feed.project([self.row(delivered=False)], [], self.now)))["verdict"]
        self.assertEqual(watch["level"], "clear")
        rejected = json.loads(json.dumps(feed.project([self.row(delivered=False, verification_text="✗ rejected")], [], self.now)))
        self.assertEqual(rejected["verdict"]["level"], "problem")
        self.assertIn("verification rejected", rejected["verdict"]["headline"])
        for projected, expected in [(79.9, "clear"), (80, "watch"), (100, "watch"), (100.1, "problem")]:
            w = {**self.fixture["limits"][0], "projected_pct": projected}
            self.assertEqual(json.loads(json.dumps(feed.project([self.row()], [w], self.now)))["verdict"]["level"], expected)
        w = {**self.fixture["limits"][0], "projected_pct": None, "pace": "exhausted now"}
        self.assertEqual(json.loads(json.dumps(feed.project([], [w], self.now)))["verdict"]["level"], "problem")
        rows = [self.row(session_id=f"fail{i}", title=f"task{i}", harness=f"h{i}", failed=True, state="failed") for i in range(10)]
        self.assertEqual(len(json.loads(json.dumps(feed.project(rows, [], self.now)))["verdict"]["reasons"]), 3)

    def test_flat_order_since_boundary_corrupt_and_cli_arguments(self):
        rows = [
            self.row(session_id="earlier", ended_at=self.now - 300),
            self.row(session_id="since"),
            self.row(session_id="working", state="running", ended_at=None),
            self.row(session_id="watch", state="queued", created_at=self.now - 600),
            self.row(session_id="problem", state="running", stuck=True),
        ]
        result = json.loads(json.dumps(feed.project(rows, [], self.now, since=self.now - 100)))
        self.assertEqual([r["session_id"] for r in rows], ["problem", "watch", "working", "since", "earlier"])
        self.assertEqual([r["section"] for r in rows], ["Needs you", "Working", "Working", "Since you left", "Earlier"])
        self.assertIn("as of", result["blind"]["headline"])
        self.assertEqual(result["expires_at"], self.now + 15)
        self.assertEqual(json.loads(json.dumps(feed.project([], [], self.now, corrupt=["broken"])))["verdict"]["level"], "blind")
        with patch.object(feed, "snapshot", return_value=result) as snapshot, patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(main(["feed", "snapshot", "--since", "123", "--ack", "a,b"]), 0)
        snapshot.assert_called_once_with(123, frozenset({"a", "b"}), [], "")

    def test_spend_fixture_exact_observed_sums(self):
        s = json.loads(json.dumps(feed.spend(self.fixture["rows"], self.now)))
        day, week = s["day"], s["week"]
        # Hand sums: 1,772,274 + 301,231; eligible cached/input = 65,802,064 / 67,517,351.
        self.assertEqual((day["runs"], day["fresh"], day["out"], day["new"]), (29, 1772274, 301231, 2073505))
        self.assertAlmostEqual(day["hit"], 100 * 65802064 / 67517351)
        self.assertEqual((week["runs"], week["fresh"], week["out"], week["new"]), (69, 3402566, 592168, 3994734))
        self.assertAlmostEqual(week["hit"], 100 * 90078507 / 93172367)
        self.assertEqual(s["new_per_run"], 3994734 / 69)
        self.assertEqual(day["failure_pct"], 15)
        self.assertEqual(week["failure_pct"], 15)
        self.assertEqual(day["commands_known"], 1)
        codex = next(lane for lane in s["harnesses"] if lane["harness"] == "codex")
        self.assertEqual(codex["week"]["median_fresh"], 55861)
        self.assertEqual(codex["level"], 0)
        self.assertTrue(any(f["kind"] == "heavy_read" for f in codex["flags"]))
        glm = next(lane for lane in s["harnesses"] if lane["harness"] == "glm")
        self.assertIsNone(glm["week"]["hit"])
        self.assertEqual(glm["level"], 0)

    def test_spend_clamps_fresh_and_hit_exempts_small_runs_and_window_edges(self):
        rows = [
            self.row(tokens={"in": 100, "cached": 200, "out": 3}),
            self.row(tokens={"in": 199999, "cached": 0, "out": 0}),
            self.row(tokens={"in": 200000, "cached": 180000, "out": 0}, created_at=self.now - 86400),
            self.row(tokens={"in": 1000, "out": 1}, created_at=self.now - 604800),
            self.row(tokens={"in": 1000000, "out": 0}, created_at=self.now - 604801),
        ]
        s = json.loads(json.dumps(feed.spend(rows, self.now)))
        self.assertEqual(s["day"]["fresh"], 219999)
        self.assertEqual(s["day"]["new"], 220002)
        self.assertEqual(s["hit"], 90)
        self.assertEqual((s["day"]["runs"], s["week"]["runs"]), (3, 4))
        self.assertEqual(json.loads(json.dumps(feed.spend([], self.now)))["day"]["hit"], None)

    def test_waste_each_rule_and_owner_action(self):
        def case(**changes: object):
            return self.row(harness="codex", model="gpt-6.1-sol", actual_model="gpt-6.1-sol", **changes)

        base = [case(session_id=f"base{i}", tokens={"in": 10000, "cached": 0, "out": 2000}, created_at=self.now - 90000) for i in range(5)]
        examples = {
            "micro": [case(session_id=f"micro{i}", tokens={"in": 1000, "out": 999}) for i in range(3)],
            "heavy_read": [case(session_id="heavy", tokens={"in": 150001, "out": 0})],
            "cache_break": [case(session_id="break", tokens={"in": 1000000, "cached": 849999, "out": 0})],
            "command_failure": [case(session_id="tax", tokens={"in": 0}, commands={"total": 4, "failed": 1})],
            "cold_start": [
                case(session_id="sibling", title="warm stream", ended_at=self.now - 200),
                case(session_id="cold", title="warm stream", tokens={"in": 60001, "out": 0}),
            ],
        }
        for kind, rows in examples.items():
            with self.subTest(kind=kind):
                s = json.loads(json.dumps(feed.spend(base + rows, self.now)))
                flags = s["harnesses"][0]["flags"]
                flag = next(f for f in flags if f["kind"] == kind)
                self.assertEqual(flag["harness"], "codex")
                self.assertTrue(flag["session_ids"])
                self.assertTrue(any(action in flag["text"] for action in ("batch", "resume", "fix", "brief")))
                if kind == "cold_start":
                    self.assertIn("title heuristic", flag["text"])
        rows = [case(session_id=f"tax{i}", tokens={"in": 0}, commands={"total": 20, "failed": 3}) for i in range(3)]
        s = json.loads(json.dumps(feed.spend(rows, self.now)))
        self.assertEqual(s["day"]["failure_pct"], 15)
        self.assertEqual(s["harnesses"][0]["flags"][0]["kind"], "command_failure")
        self.assertEqual(s["level"], 1)
        for alias in ("sol", "astra", "sonnet", "fable", "haiku"):
            harness = "codex" if alias in ("sol", "astra") else "claude"
            rows = [
                self.row(session_id=str(i), harness=harness, model=alias, actual_model=alias, tokens={"in": 0, "out": 0}) for i in range(3)
            ]
            flags = json.loads(json.dumps(feed.spend(rows, self.now)))["harnesses"][0]["flags"]
            self.assertEqual(any(f["kind"] == "micro" for f in flags), alias != "haiku")

    def test_warm_sibling_title_heuristic_boundaries(self):
        r = self.row(title="pane strip spend", parent_id="parent")
        for title, parent, gap, expected in [
            ("pane strip spend", "other", 3599, True),
            ("pane strip spend", "parent", 3600, False),
            ("pane strip spend tests", "parent", 20, True),
            ("pane strip spend tests", "other", 20, False),
            ("unrelated", "parent", 20, False),
            ("pane strip spend", "parent", -1, False),
        ]:
            sibling = self.row(title=title, parent_id=parent, ended_at=self.now - gap)
            self.assertEqual(warm_sibling(r, [sibling], self.now), expected)

    def test_cache_verdict_exact_boundaries_and_model_families(self):
        base = metrics([])
        for hit, ratio, failure, peak, expected in [
            (90, 1.5, 0, 400000, 0),
            (89.99, 1, 0, 0, 1),
            (80, 1, 0, 0, 1),
            (79.99, 1, 0, 0, 2),
            (95, 1.50001, 0, 0, 1),
            (95, 2.5, 0, 0, 1),
            (95, 2.50001, 0, 0, 2),
            (95, 1, 15, 0, 1),
            (95, 1, 14.99, 0, 0),
            (95, 1, 0, 400001, 2),
            (None, 1, 0, 0, 0),
        ]:
            d = {**base, "hit": hit, "new_per_run": ratio * 100, "failure_pct": failure}
            self.assertEqual(cache_level(cast(Metrics, d), {**base, "new_per_run": 100}, peak), expected)
        rows = [self.row(session_id="read", actual_model="sonnet", tokens={"in": 1000000, "cached": 590000, "out": 1})]
        result = json.loads(json.dumps(feed.project(rows, [], self.now)))
        self.assertEqual(result["verdict"]["level"], "clear")
        self.assertNotIn("heavy read", result["verdict"]["headline"])
        self.assertLessEqual(len(result["verdict"]["reasons"]), 3)
        rows += [self.row(session_id="haiku", actual_model="haiku", tokens={"in": 3000000, "cached": 3000000})]
        lane = json.loads(json.dumps(feed.spend(rows, self.now)))["harnesses"][0]
        self.assertEqual(len(lane["models"]), 2)
        self.assertEqual(lane["level"], 2)

    def test_activity_window_overlap_all_states_and_collapsed_lanes(self):
        rows = [
            self.row(session_id=state, harness=harness, state=state, started_at=None, ended_at=None)
            for state, harness in [
                ("queued", "codex"),
                ("launching", "claude"),
                ("verifying", "zai"),
                ("running", "grok"),
                ("done", "deepseek"),
                ("done", "pi"),
            ]
        ]
        rows += [self.row(session_id="old", ended_at=self.now - 86401, started_at=self.now - 90000)]
        for since, seconds in [(self.now, 21600), (self.now - 40000, 40000), (self.now - 90000, 86400)]:
            a = json.loads(json.dumps(feed.activity_strip(rows, self.now, since)))
            self.assertEqual((a["start"], a["end"]), (self.now - seconds, self.now))
            self.assertEqual([lane["harness"] for lane in a["lanes"]], ["codex", "claude", "glm", "grok", "other"])
            self.assertEqual(sum(len(lane["session_ids"]) for lane in a["lanes"]), 6)
        self.assertEqual(feed.activity_strip(rows[-1:], self.now, self.now)["lanes"], [])

    def test_persisted_command_counts_are_numeric_only_and_absent_is_omitted(self):
        raw = session_record(
            session_id="counted",
            parent_id="owner",
            state="done",
            created_at=self.now - 60,
            tokens={"in": 100, "cached": 0, "out": 10},
            accounting={"commands": 20, "commands_failed": 3},
        )
        r = feed.row(raw, self.now)
        self.assertEqual(r["commands"], {"total": 20, "failed": 3})
        self.assertNotIn("synthetic-private", json.dumps(r))
        s = json.loads(json.dumps(feed.spend([r], self.now)))
        self.assertEqual(s["day"]["failure_pct"], 15)
        self.assertEqual(s["level"], 1)
        for counts in [
            None,
            dict[str, int](),
            {"total": 20},
            {"total": -1, "failed": 3},
            {"total": "20", "failed": 3},
            {"total": 2, "failed": 3},
            {"total": True, "failed": 0},
        ]:
            raw["usage"]["accounting"].pop("commands", None)
            raw["usage"]["accounting"].pop("commands_failed", None)
            if isinstance(counts, dict):
                raw["usage"]["accounting"].update({"commands": counts.get("total"), "commands_failed": counts.get("failed")})
            self.assertNotIn("commands", feed.row(raw, self.now))

    def test_current_session_usage_thresholds_unknowns_and_cli(self):
        for percent, color in [
            (0, "muted"),
            (62, "muted"),
            (69.9, "muted"),
            (70, "warning"),
            (84.9, "warning"),
            (85, "error"),
            (88, "error"),
        ]:
            usage = feed.session_usage(f"{percent}:3.40")
            self.assertEqual(usage["context_color"], color)
            projected = feed.project([], [], self.now, usage=usage)
            verdict = cast(Record, projected["verdict"])
            self.assertEqual(verdict["level"], "watch" if percent >= 85 else "clear")
            reasons = cast(list[Record], verdict["reasons"])
            self.assertEqual(reasons, [])
            if percent >= 85:
                self.assertEqual(verdict["headline"], f"This session context {percent:g}%: compact or hand off · ~$3.40")
        self.assertEqual(feed.session_usage(""), {})
        for value in [":", ":0", "84:"]:
            usage = feed.session_usage(value)
            self.assertEqual(cast(Record, feed.project([], [], self.now, usage=usage)["verdict"])["level"], "clear")
        self.assertEqual(feed.session_usage("85:")["cost_usd"], None)
        for value in ["nan:0", "101:0", "-1:0", "1:inf", "1:-1", "bad", "1:2:3"]:
            with self.assertRaises(ValueError):
                feed.session_usage(value)
        with patch.object(quota, "snapshot", return_value={}), patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(main(["feed", "snapshot", "--usage", "88:3.4"]), 0)
        self.assertEqual(json.loads(out.getvalue())["session_usage"]["cost_usd"], 3.4)

    def test_command_ratios_use_observed_counts_per_harness_and_window(self):
        rows = [
            self.row(session_id="today", harness="codex", commands={"total": 20, "failed": 3}),
            self.row(session_id="old", harness="codex", created_at=self.now - 86401, commands={"total": 80, "failed": 1}),
            self.row(session_id="unknown", harness="codex", commands=None),
            self.row(session_id="claude", harness="claude", commands={"total": 10, "failed": 0}),
        ]
        result = json.loads(json.dumps(feed.spend(rows, self.now)))
        lanes = {lane["harness"]: lane for lane in result["harnesses"]}
        self.assertEqual(lanes["codex"]["day"]["failure_pct"], 15)
        self.assertEqual(lanes["codex"]["week"]["failure_pct"], 4)
        self.assertEqual(lanes["codex"]["day"]["commands_known"], 1)
        self.assertIn("command counts partial", lanes["codex"]["detail"][0])
        self.assertEqual(lanes["claude"]["day"]["failure_pct"], 0)
        zero = metrics([self.row(commands={"total": 0, "failed": 0})])
        self.assertEqual(zero["commands_known"], 1)
        self.assertNotIn("failure_pct", zero)
