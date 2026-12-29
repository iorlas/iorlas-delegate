"""Hermetic JSON console and HTTP handler tests; no sockets, accounts or built frontend required."""

from __future__ import annotations

import io
import json
import os
import tempfile
import time
import unittest
from datetime import UTC, datetime
from email.message import Message
from pathlib import Path
from typing import override
from unittest.mock import patch

from any_agent import sum_usage
from app_dirs import config_dir
from sessions import session_record

from delegate import console, upgrade, web
from delegate.records import ActivitySummary, ConsoleRow, Counts, Session, wire_session
from delegate.registry import Record, Registry, Request, owner_label

NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}
HOSTILE = '</script><img src=x onerror="alert(1)"> &'
NOW = 2000000.0


class PingReply(io.BytesIO):
    status = 200


def command(identifier: str, reason: str = "ok", text: str = "make", code: int = 0, **extra: object) -> Record:
    return {"k": "command", "s": "finished", "at": 0, "id": identifier, "t": text, "x": code, "reason": reason, **extra}


def token_event(at: float, outgoing: int, incoming: int = 100, cached: int = 50) -> Record:
    return {
        "timestamp": datetime.fromtimestamp(at, UTC).isoformat(),
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {"last_token_usage": {"input_tokens": incoming, "cached_input_tokens": cached, "output_tokens": outgoing}},
        },
    }


class Console(unittest.TestCase):
    @override
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "DELEGATE_DATA_DIR": str(self.home / "data"),
                "CLAUDE_CODE_SESSION_ID": "parent",
                "PATH": str(self.home / "bin"),
                "XDG_CONFIG_HOME": str(self.home / "config"),
                "CODEX_HOME": str(self.home / "codex"),
            },
            clear=True,
        )
        env.start()
        self.addCleanup(env.stop)
        for name, value in (("delegate.registry.identity", NATIVE), ("delegate.registry.observation", "matching")):
            fixture = patch(name, return_value=value)
            fixture.start()
            self.addCleanup(fixture.stop)
        self.quota = patch("delegate.console.quota.snapshot", return_value={})
        self.quota.start()
        self.addCleanup(self.quota.stop)
        self.brief = self.home / "brief"
        self.brief.write_text(HOSTILE + " full brief " * 100)
        self.registry = Registry()
        self.data = console.Data(self.registry)
        console.activity_summary.cache_clear()
        console.rollout.cache_clear()

    def create(self, state: str = "done", *, title: str = "", owner: str = ""):
        directory = self.registry.create(
            Request("codex", "model", "high", str(self.home), str(self.brief), requested="Sol", role="build", title=title, owner=owner)
        )
        self.registry.update(directory, **session_record(state=state, created_at=NOW - 300, started_at=NOW - 200))
        if state in ("done", "failed", "stopped"):
            self.registry.finish(directory, session_record(state=state))
        return directory

    def test_corrupt_record_is_reported_and_legacy_is_skipped(self):
        good = self.create()
        for bad, text in (("truncated", '{"state": "do'), ("wrongtype", "[]"), ("flat", '{"state":"done"}')):
            directory = self.registry.path(bad)
            directory.mkdir()
            (directory / "state.json").write_text(text)
            data = self.overview()
            self.assertEqual([row["session_id"] for row in data["rows"]], [good.name])
            self.assertEqual(bad in data["corrupt"], bad != "flat")

    def write_activity(self, directory: Path, items: list[Record]):
        (directory / "activity.jsonl").write_text("".join(json.dumps(item) + "\n" for item in items))

    def overview(self):
        self.data.refreshed = float("-inf")
        with patch("delegate.console.time.time", return_value=NOW):
            return self.data.overview()

    def request(self, path: str, method: str = "GET", body: bytes = b"", **headers: str):
        hub = web.Hub(self.registry)
        hub.origin = "http://127.0.0.1:1234"
        server = object.__new__(web.Loopback)
        server.owner = hub
        handler = object.__new__(web.Handler)
        handler.server = server
        handler.path = path
        handler.requestline = f"{method} {path} HTTP/1.1"
        handler.command = method
        handler.request_version = "HTTP/1.1"
        handler.headers = Message()
        for key, value in {"Host": "127.0.0.1:1234", "Content-Length": str(len(body)), **headers}.items():
            handler.headers[key] = value
        handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
        with patch("delegate.console.time.time", return_value=NOW):
            getattr(handler, "do_" + method)()
        head, content = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        lines = head.decode().split("\r\n")
        return int(lines[0].split()[1]), dict(line.split(": ", 1) for line in lines[1:]), content

    def test_conversation_metadata_and_spend_identity(self):
        directory = self.create(owner="Chosen name")
        self.registry.update(directory, **session_record(host_session_id="host-reference"))
        row = self.overview()["rows"][0]
        self.assertEqual(row["owner"], "Chosen name")
        self.assertNotIn("host_session_id", row)
        self.assertEqual(self.data.session(directory.name)["host_session_id"], "host-reference")
        now = datetime(2026, 12, 12, 12).timestamp()
        base: Session = session_record(parent_id="scope-a", harness="codex", model="same", created_at=now, owner="Same")
        rows = [base, session_record(base, parent_id="scope-b"), session_record(base, owner="New name", created_at=now + 1)]
        with patch("delegate.console.time.time", return_value=now + 2), patch.object(self.data, "sessions", return_value=rows):
            groups = self.data.spend(7)["rows"]
        self.assertEqual(
            [(r["parent_id"], r["owner_label"], r["sessions"]) for r in groups], [("scope-a", "New name", 2), ("scope-b", "Same", 1)]
        )

    def test_spend_missing_invalid_lanes_and_session_binding(self):
        directory = self.create()
        self.registry.update(directory, **session_record(lane_name="project-api", lane_kind="subscription", route="project"))
        code, _, body = self.request("/api/session?id=" + directory.name)
        self.assertEqual(code, 200)
        self.assertEqual((json.loads(body)["lane_name"], json.loads(body)["route"]), ("project-api", "project"))
        code, _, body = self.request("/api/spend?days=7")
        self.assertEqual(code, 200)
        self.assertEqual((json.loads(body)["lanes"], json.loads(body)["lanes_error"]), ([], None))
        path = config_dir("delegate") / "lanes.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("invalid JSON")
        code, _, body = self.request("/api/spend?days=7")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["lanes"], [])
        self.assertEqual(json.loads(body)["lanes_error"], "Invalid lanes.json configuration.")
        path.write_text(
            json.dumps(
                {
                    "lanes": {"project-api": {"harness": "claude", "kind": "subscription"}},
                    "routes": {"project": {"steps": [{"lane": "project-api"}]}},
                }
            )
        )
        row = self.registry.read(directory, "state.json")
        self.registry.put(directory, "attempt-" + row["liveness"]["attempt_id"] + ".json", row)
        code, _, body = self.request("/api/spend?days=7")
        self.assertEqual(code, 200)
        lane = json.loads(body)["lanes"][0]
        self.assertEqual((lane["name"], lane["kind"], lane["sessions"]), ("project-api", "subscription", 1))
        self.assertIsNone(lane["spent_usd"])
        self.assertEqual(len(json.loads(body)["rows"]), 1)

    def test_spend_attempts_missing_role_calendar_boundaries_and_cache(self):
        now = datetime(2026, 12, 12, 12).timestamp()
        midnight = datetime(2026, 12, 12).timestamp()
        directory = self.create()
        self.registry.update(directory, **session_record(created_at=midnight))
        self.registry.finish(
            directory,
            session_record(
                state="done",
                attempts=[
                    session_record(
                        harness="codex",
                        model="first",
                        state="failed",
                        outcome={"reason": "rate_limited"},
                        summary={"res": {"tokens": {"in": 100, "cached": 40, "out": 10}}},
                    ),
                    session_record(
                        harness="claude",
                        model="second",
                        state="done",
                        summary={"res": {"tokens": {"in": 200, "cached": 50, "out": 20}}},
                    ),
                ],
            ),
        )
        missing = self.create()
        state_record = self.registry.read(missing, "state.json")
        state_record["identity"].pop("role")
        self.registry.put(missing, "state.json", state_record)
        self.registry.update(missing, **session_record(created_at=midnight - 1))
        with (
            patch("delegate.console.time.time", return_value=now),
            patch.object(self.registry, "list_all", wraps=self.registry.list_all) as scan,
        ):
            self.data.overview()
            result = self.data.spend(2)
            self.assertEqual(scan.call_count, 1)
            self.assertEqual(
                result["totals"],
                {
                    "in": 300,
                    "cached": 90,
                    "out": 30,
                    "reasoning": None,
                    "sessions": 2,
                    "usage_incomplete": True,
                    "unknown_sessions": 1,
                    "top_session_tokens": [330],
                },
            )
            self.assertEqual([row["day"] for row in result["rows"]], ["2026-12-11", "2026-12-12", "2026-12-12"])
            self.assertEqual(result["rows"][0]["role"], "unknown")
            self.assertEqual(result["rows"][0]["sessions"], 1)
            self.assertEqual(self.data.spend(0)["totals"]["sessions"], 1)
            self.assertEqual(self.data.spend(90)["days"], 30)
            detail = self.data.session(directory.name)
            tokens = detail["tokens"]
            if tokens is None:
                self.fail("completed session must expose tokens")
            self.assertEqual(tokens["in"], 300)
            self.assertEqual(len(detail["attempts"]), 2)

    def test_spend_repeated_model_counts_session_once_and_excludes_outside_days(self):
        now = datetime(2026, 12, 12, 12).timestamp()
        attempt: Session = session_record(harness="codex", model="same", tokens={"in": 10, "cached": 3, "out": 2})
        base: Session = session_record(
            parent_id="parent",
            harness="codex",
            model="same",
            role="build",
            created_at=now,
            attempts=[attempt, attempt],
        )
        rows = [base, session_record(base, created_at=datetime(2026, 12, 5).timestamp()), session_record(base, created_at=now + 1)]
        with patch("delegate.console.time.time", return_value=now), patch.object(self.data, "sessions", return_value=rows):
            result = self.data.spend(7)
        self.assertEqual(
            result["totals"],
            {
                "in": 20,
                "cached": 6,
                "out": 4,
                "reasoning": None,
                "sessions": 1,
                "usage_incomplete": None,
                "unknown_sessions": 0,
                "top_session_tokens": [24],
            },
        )
        self.assertEqual(result["rows"][0]["sessions"], 1)

    def test_spend_known_lower_bounds_missing_attempts_and_distinct_unknown_sessions(self):
        now = datetime(2026, 12, 12, 12).timestamp()
        base: Session = session_record(parent_id="parent", harness="codex", model="same", created_at=now)
        known: Session = session_record(harness="codex", model="same", tokens={"in": 100, "cached": 30, "out": 20})
        missing: Session = session_record(harness="codex", model="same")
        partial: Session = session_record(harness="claude", model="partial", tokens={"in": None, "cached": None, "out": 40})
        rows = [
            session_record(base, attempts=[known, missing, missing, partial]),
            session_record(base, attempts=[missing]),
            session_record(base, attempts=[session_record(known, tokens={"in": 0, "cached": 0, "out": 0})]),
        ]
        with patch("delegate.console.time.time", return_value=now), patch.object(self.data, "sessions", return_value=rows):
            result = self.data.spend(7)
        self.assertEqual(
            result["totals"],
            {
                "in": 100,
                "cached": 30,
                "out": 60,
                "reasoning": None,
                "sessions": 3,
                "unknown_sessions": 2,
                "top_session_tokens": [160, 0],
                "usage_incomplete": True,
            },
        )
        same = next(row for row in result["rows"] if row["model"] == "same")
        self.assertEqual((same["in"], same["out"], same["unknown_sessions"]), (100, 20, 2))
        self.assertEqual(same["sessions"], 3)
        blank: Counts = {"in": None, "cached": None, "out": None, "reasoning": None, "usage_incomplete": True}
        self.assertIsNone(console.spend_counts([blank])["in"])

        def full(reasoning: int | None) -> Counts:
            return {"in": 5, "cached": 1, "out": 3, "reasoning": reasoning, "usage_incomplete": False}

        both = console.spend_counts([full(2), full(1), full(None)])
        self.assertEqual((both["reasoning"], both["usage_incomplete"]), (3, False))  # unreported reasoning is not unknown
        self.assertIsNone(console.spend_counts([full(None)])["reasoning"])
        # Session records continue to propagate missing attempt fields.
        self.assertIsNone(sum_usage([console.usage(known), console.usage(missing)]).input)

    def test_spend_unknown_groups_do_not_erase_known_period_totals(self):
        now = datetime(2026, 12, 12, 12).timestamp()
        base: Session = session_record(parent_id="parent", harness="codex", model="known", created_at=now)
        known: Session = session_record(base, tokens={"in": 1000, "cached": 400, "out": 200}, usage_incomplete=False)
        missing = session_record(base, model="unknown")
        rows = [known] * 75 + [missing] * 12
        with patch("delegate.console.time.time", return_value=now), patch.object(self.data, "sessions", return_value=rows):
            result = self.data.spend(7)
        self.assertEqual(
            result["totals"],
            {
                "in": 75000,
                "cached": 30000,
                "out": 15000,
                "reasoning": None,
                "sessions": 87,
                "unknown_sessions": 12,
                "top_session_tokens": [1200, 1200, 1200],
                "usage_incomplete": True,
            },
        )
        unknown = next(row for row in result["rows"] if row["model"] == "unknown")
        self.assertIsNone(unknown["in"])
        self.assertIsNone(unknown["out"])
        self.assertEqual(unknown["unknown_sessions"], 12)
        with patch("delegate.console.time.time", return_value=now), patch.object(self.data, "sessions", return_value=[]):
            empty = self.data.spend(7)["totals"]
        self.assertEqual(empty["in"], 0)
        self.assertEqual(empty["top_session_tokens"], [])

    def test_spend_calendar_metadata_uses_server_timezone(self):
        previous = os.environ.get("TZ")
        try:
            os.environ["TZ"] = "EST5EDT,M3.2.0,M11.1.0"
            time.tzset()
            now = datetime(2026, 3, 9, 2, tzinfo=UTC).timestamp()
            with patch("delegate.console.time.time", return_value=now):
                result = self.data.spend(2)
            self.assertEqual(result["calendar_days"], ["2026-03-07", "2026-03-08"])
            self.assertEqual(result["period_start"], datetime(2026, 3, 7, 5, tzinfo=UTC).timestamp())
            self.assertEqual(datetime.fromtimestamp(now, UTC).date().isoformat(), "2026-03-09")
        finally:
            if previous is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = previous
            time.tzset()

    def test_spend_http_query_validation(self):
        for query, days in (("", 30), ("?days=0", 1), ("?days=99", 30)):
            code, _, body = self.request("/api/spend" + query)
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body)["days"], days)
        for query in ("?days=bad", "?days=", "?days=7&days=30"):
            self.assertEqual(self.request("/api/spend" + query)[0], 400)

    def test_row_fields_and_evidence_counts(self):
        directory = self.create(title="", owner="Owner " + HOSTILE)
        self.registry.update(directory, **session_record(stop_requested=True, actual_model="actual"))
        tokens = {"in": 1000, "cached": 700, "out": 50}
        self.registry.finish(
            directory,
            session_record(state="done", actual_model="actual", summary={"text": "ok", "res": {"tokens": tokens}}),
        )
        self.write_activity(
            directory,
            [
                command("one", s="running"),
                command("one", at=NOW - 20, d=2000),
                command("two", "no_match", "rg no_match", 1),
                command("three", "denied", "rg private", 1),
                {"k": "message", "t": "message", "at": NOW - 10},
            ],
        )
        row = self.overview()["rows"][0]
        expected = set(console.FIELDS) | {
            "owner_label",
            "launcher_name",
            "verification",
            "verification_text",
            "owner",
            "stop_requested",
            "stuck",
            "answered",
            "delivered",
            "last_activity_at",
            "tokens",
            "usage_incomplete",
            "commands",
            "problems",
        }
        self.assertEqual(set(row), expected)
        raw = self.registry.status(directory.name)
        for field in console.FIELDS:
            self.assertEqual(dict(row)[field], self.brief.read_text()[:60] if field == "title" else wire_session(raw).get(field), field)
        self.assertEqual(row["owner_label"], "Owner " + HOSTILE)
        self.assertEqual(row["commands"], {"total": 3, "failed": 1})
        self.assertEqual(row["last_activity_at"], NOW - 10)
        self.assertEqual(row["tokens"], tokens)
        self.assertEqual(row["problems"], ["1 of 3 commands failed", "sandbox denial"])
        self.assertTrue(row["stop_requested"])
        self.assertTrue(row["answered"])

    def test_defaults_last_command_end_and_persisted_problems(self):
        directory = self.create()
        row = self.overview()["rows"][0]
        self.assertEqual(row["owner_label"], owner_label(self.registry.status(directory.name)))
        self.assertEqual(row["last_activity_at"], NOW - 200)
        self.assertFalse(row["answered"])
        self.assertIsNone(row["tokens"])
        self.assertIsNone(row["owner"])
        self.assertEqual(row["commands"], {"total": 0, "failed": 0})
        self.write_activity(directory, [command("one", at=NOW - 30, d=5000)])
        self.assertEqual(self.overview()["rows"][0]["last_activity_at"], NOW - 25)
        self.registry.finish(directory, session_record(state="done", problems=[HOSTILE], summary={"res": {"tokens": {"out": 0}}}))
        row = self.overview()["rows"][0]
        self.assertEqual(row["problems"], [HOSTILE])
        self.assertEqual(row["tokens"], {"in": None, "cached": None, "out": 0})
        self.registry.update(directory, **session_record(started_at=None))
        (directory / "activity.jsonl").unlink()
        self.assertEqual(self.overview()["rows"][0]["last_activity_at"], NOW - 300)

    def test_history_window_paging_and_deep_link(self):
        directory = self.create()
        base = self.registry.status(directory.name)
        rows = [session_record(base, session_id=f"{i:032x}", created_at=NOW - i, ended_at=NOW - 2 * console.DAY) for i in range(65)]
        with patch.object(self.registry, "list_all", return_value=list(reversed(rows))):
            page = self.data.history()
            self.assertEqual((len(page["rows"]), page["next"], page["remaining"]), (50, 50, 15))
            second = self.data.history(50)
            self.assertEqual((len(second["rows"]), second["remaining"]), (15, 0))
        self.registry.update(directory, **session_record(created_at=NOW - 100 * console.DAY, ended_at=NOW - 99 * console.DAY))
        self.assertEqual(self.overview()["rows"][0]["session_id"], directory.name)
        self.assertEqual(self.data.session(directory.name)["session_id"], directory.name)
        for query in ("-1", "no", "", "1&offset=2", "9" * 100):
            self.assertEqual(self.request("/api/history?offset=" + query)[0], 400)
        self.assertEqual(self.request("/api/history")[0], 200)

    def test_overview_retains_old_undelivered_results_without_reading_delivered_summaries(self):
        directories = [self.create(title="Finished") for _ in range(30)]
        for i, directory in enumerate(directories):
            os.utime(directory / "result.json", (NOW - i, NOW - i))
            self.registry.update(directory, **session_record(created_at=NOW - 1000 + i, delivered=i != 28))
        (directories[-1] / "state.json").write_text("bad")  # omitted corruption is reported
        pending = self.create(state="unknown", title="No result")
        with (
            patch.object(self.data, "summary", wraps=self.data.summary) as read,
            patch("delegate.registry.Registry.status", autospec=True, side_effect=Registry.status) as status,
        ):
            result = self.overview()
        expected = {directory.name for directory in directories[:10]} | {directories[28].name, pending.name}
        self.assertEqual({r["session_id"] for r in result["rows"]}, expected)
        self.assertEqual({call.args[0]["identity"]["session_id"] for call in read.call_args_list}, expected)
        self.assertEqual({call.args[1] for call in status.call_args_list}, expected)
        self.assertEqual(result["history_omitted"], 19)
        self.assertIn(directories[-1].name, result["corrupt"])
        self.assertNotIn("speed", result)
        self.registry.update(directories[28], **session_record(delivered=True))
        acknowledged = self.overview()
        self.assertNotIn(directories[28].name, {row["session_id"] for row in acknowledged["rows"]})
        self.assertEqual(acknowledged["history_omitted"], 20)

    def test_launcher_resolves_once_per_group_per_response(self):
        directory = self.create()
        base = self.registry.status(directory.name)
        rows = [session_record(base, session_id=f"{i:032x}") for i in range(40)]
        with patch("delegate.console.launcher_name", return_value="Exact name") as name:
            result = self.data.rows(rows)
            self.assertTrue(all(r["launcher_name"] == "Exact name" for r in result))
            name.assert_called_once()
        with patch("delegate.console.launcher_name", return_value="Renamed"):
            self.assertEqual(self.data.rows(rows)[0]["launcher_name"], "Renamed")

    def test_history_keeps_older_denial_evidence(self):
        directory = self.create()
        self.registry.update(directory, **session_record(created_at=NOW - 8 * console.DAY, ended_at=NOW - 2 * console.DAY))
        self.write_activity(directory, [command("denial", "denied")])
        self.assertEqual(len(self.overview()["rows"]), 1)
        page = self.data.history()
        self.assertEqual([i["kind"] for i in page["issues"]], ["denied"])
        self.assertEqual(page["rows"][0]["session_id"], directory.name)

    def test_incremental_activity_physical_offsets_and_torn_line(self):
        directory = self.create()
        path = directory / "activity.jsonl"
        path.write_bytes(json.dumps({"k": "message", "t": HOSTILE}).encode() + b'\nbad\n[]\n{"k":"message","t":"torn')
        first = self.data.session(directory.name)
        self.assertEqual(first["next"], 3)
        self.assertEqual([item["n"] for item in first["activity"]], [0])
        self.assertEqual(first["activity"][0]["t"], HOSTILE)
        with path.open("ab") as stream:
            stream.write(b'"}\n')
        second = self.data.session(directory.name, first["next"])
        self.assertEqual(second["activity"], [{"k": "message", "t": "torn", "n": 3, "cut": False}])
        self.assertEqual(second["next"], 4)
        self.assertEqual(self.data.session(directory.name, 4)["activity"], [])
        self.assertEqual(self.data.session(directory.name, 100)["next"], 100)
        path.unlink()
        self.assertEqual(self.data.session(directory.name)["next"], 0)

    def test_detail_full_answer_brief_cap_and_activity_wire_fields(self):
        self.brief.write_text(HOSTILE + "b" * 40000)
        directory = self.create(title=HOSTILE)
        answer = HOSTILE + "a" * 40000
        transcript = {"path": None, "unavailable": HOSTILE}
        self.registry.finish(directory, session_record(state="done", summary={"text": answer}, activity_capped=True, transcript=transcript))
        self.write_activity(directory, [command("one", "no_match", "rg search", 1, at=12, d=100, out="x" * 1600, out_cut=True, w=5)])
        code, headers, body = self.request("/api/session?id=" + directory.name)
        self.assertEqual(code, 200)
        self.assertEqual(headers["Content-Type"], "application/json")
        detail = json.loads(body)
        self.assertEqual(detail["title"], HOSTILE)
        self.assertEqual(detail["answer"], answer)
        self.assertEqual(detail["brief"], self.brief.read_text()[:32000])
        self.assertEqual(detail["transcript"], transcript)
        self.assertEqual(detail["session_dir"], str(directory))
        self.assertTrue(detail["capped"])
        self.assertEqual(detail["turns"], [])
        item = detail["activity"][0]
        self.assertEqual(
            item,
            {
                "k": "command",
                "s": "finished",
                "id": "one",
                "t": "rg search",
                "x": 1,
                "reason": "no_match",
                "at": 12,
                "d": 100,
                "o": "x" * 1500,
                "cut": True,
                "w": 5,
                "n": 0,
            },
        )

    def test_hostile_strings_are_json_and_never_inserted_in_static_html(self):
        directory = self.create(title=HOSTILE)
        self.write_activity(directory, [{"k": "message", "t": HOSTILE}])
        for route in ("/api/overview", "/api/session?id=" + directory.name):
            code, headers, body = self.request(route)
            self.assertEqual((code, headers["Content-Type"]), (200, "application/json"))
            data = json.loads(body)
            self.assertEqual((data["rows"][0] if "rows" in data else data)["title"], HOSTILE)
            self.assertNotIn("html", data)
        detail = json.loads(self.request("/api/session?id=" + directory.name)[2])
        self.assertEqual(detail["brief"], self.brief.read_text())
        self.assertEqual(detail["activity"][0]["t"], HOSTILE)
        dist = self.home / "dist"
        dist.mkdir()
        (dist / "index.html").write_text("<!doctype html><div id=root></div>")
        with patch("delegate.web.DIST", dist):
            self.assertNotIn(HOSTILE.encode(), self.request("/")[2])

    def test_rollout_turns_speed_median_sample_count_window_and_cache(self):
        directory = self.create()
        path = directory / "rollout.jsonl"
        events = [token_event(NOW - 40, 1), token_event(NOW - 30, 100), token_event(NOW - 20, 300), token_event(NOW - 10, 200)]
        path.write_text(
            'bad\n[]\n{"payload":null}\n' + "".join(json.dumps(event) + "\n" for event in events) + json.dumps(token_event(NOW, 500))[:-1]
        )
        self.registry.finish(directory, session_record(state="done", actual_model="actual", transcript={"path": str(path)}))
        row = self.registry.status(directory.name)
        detail = self.data.session(directory.name)
        self.assertEqual(
            detail["turns"],
            [
                {
                    "at": NOW - seconds,
                    "in": 100,
                    "cached": 50,
                    "out": out,
                    "model": "",
                    "duration": None if seconds == 40 else 10,
                    "usage_incomplete": False,
                }
                for seconds, out in ((40, 1), (30, 100), (20, 300), (10, 200))
            ],
        )
        expected = [{"model": "actual", "harness": "codex", "tokens_per_s": 20, "turns": 3, "window_days": 7}]
        with patch("delegate.console.time.time", return_value=NOW):
            self.assertEqual(self.data.spend()["speed"], expected)
        self.assertEqual(console.speed([row, row], NOW), expected)
        hits = console.rollout.cache_info().hits
        self.data.session(directory.name)
        self.assertGreater(console.rollout.cache_info().hits, hits)
        self.assertEqual(console.speed([row], NOW + 8 * console.DAY), [])
        path.write_text(json.dumps(token_event(NOW - 5, 2)) + "\n")
        self.assertEqual(len(self.data.session(directory.name)["turns"]), 1)
        path.unlink()
        self.assertEqual(self.data.session(directory.name)["turns"], [])
        with patch("delegate.console.time.time", return_value=NOW):
            self.assertEqual(self.data.spend()["speed"], [])

    def test_speed_uses_report_models_and_deduplicates_running_totals(self):
        directory = self.create()
        path = directory / "rollout.jsonl"
        first, second = token_event(NOW - 20, 10), token_event(NOW - 10, 100)
        payload = second["payload"]
        if not isinstance(payload, dict) or not isinstance(payload["info"], dict):
            self.fail("token event must have an info object")
        payload["info"]["total_token_usage"] = {"output_tokens": 110}
        context = {"type": "turn_context", "payload": {"model": "reported"}}
        path.write_text("".join(json.dumps(e) + "\n" for e in (first, context, second, second)))
        row = session_record(self.registry.status(directory.name), transcript={"path": str(path)}, actual_model="fallback")
        self.assertEqual(len(console.turns(row)), 2)
        self.assertEqual(
            console.speed([row, row], NOW), [{"model": "reported", "harness": "codex", "tokens_per_s": 10, "turns": 1, "window_days": 7}]
        )

    def test_speed_ignores_non_codex_invalid_durations_and_missing_usage(self):
        directory = self.create()
        path = directory / "rollout.jsonl"
        events = [
            token_event(NOW - 10, 1),
            token_event(NOW - 10, 100),
            token_event(NOW - 20, 100),
            token_event(NOW - 5, 0),
            {"timestamp": "broken", "payload": {"type": "token_count", "info": None}},
        ]
        path.write_text("".join(json.dumps(event) + "\n" for event in events))
        row = session_record(self.registry.status(directory.name), transcript={"path": str(path)})
        self.assertEqual(
            console.speed([row], NOW), [{"model": "model", "harness": "codex", "tokens_per_s": 0, "turns": 1, "window_days": 7}]
        )
        self.assertEqual(console.turns(session_record(row, harness="claude")), ())

    def test_issues_all_kinds_and_exact_thresholds(self):
        directory = self.create(state="running")
        self.write_activity(directory, [command("1", "denied"), command("2", "crashed"), command("3"), command("4")])
        base = self.registry.status(directory.name)
        rows = [session_record(base, session_id=f"{i:032x}", created_at=NOW - i, tokens={"in": 1_000_000}) for i in range(10)]
        rows[0]["usage"]["tokens"] = {"in": 3_100_000}
        limits = {
            "codex": {
                "at": NOW,
                "reached": None,
                "windows": [{"name": "primary", "used": 80, "resets_at": NOW + 100, "window_minutes": 10080}],
            }
        }
        with patch.object(self.registry, "recent", return_value=(rows, 0)), patch("delegate.console.quota.snapshot", return_value=limits):
            overview = self.overview()
        self.assertEqual(overview["quota"], limits)
        found = overview["issues"]
        self.assertEqual({item["kind"] for item in found}, {"quiet", "failing", "denied", "crashed", "expensive", "limit", "spawns"})
        self.assertEqual([item["session"] for item in found if item["kind"] == "spawns"], [rows[0]["identity"]["session_id"]])
        self.assertEqual([item["session"] for item in found if item["kind"] == "expensive"], [rows[0]["identity"]["session_id"]])
        self.assertTrue(all(set(item) == {"session", "kind", "text"} for item in found))
        row = ConsoleRow(overview["rows"][0], last_activity_at=NOW - 120, commands={"total": 4, "failed": 1}, tokens=None)
        summary: ActivitySummary = {"reasons": set()}
        self.assertEqual({i["kind"] for i in console.issues([row], [summary], None, NOW)}, {"quiet", "failing"})
        row.update(last_activity_at=NOW - 119, commands={"total": 3, "failed": 1})
        self.assertEqual(
            console.issues(
                [row],
                [summary],
                {
                    "codex": {
                        "at": NOW,
                        "reached": None,
                        "windows": [{"name": "primary", "used": 79.99, "resets_at": None, "window_minutes": 300}],
                    }
                },
                NOW,
            ),
            [],
        )
        row.update(commands={"total": 5, "failed": 1}, state="launching", last_activity_at=NOW - 1000)
        self.assertEqual(console.issues([row], [summary], None, NOW), [])

    def test_issue_expensive_strict_median_per_model_and_spawn_window(self):
        directory = self.create()
        base = self.data.row(self.registry.status(directory.name))
        rows = [ConsoleRow(base, session_id=str(i), created_at=NOW - 600, tokens={"in": 1_000_000}) for i in range(10)]
        rows[0]["tokens"] = {"in": 3_000_000}
        summaries: list[ActivitySummary] = [{"reasons": set()}] * len(rows)
        self.assertEqual([i["kind"] for i in console.issues(rows, summaries, None, NOW)], ["spawns"])
        rows[-1]["created_at"] -= 0.01
        self.assertEqual(console.issues(rows, summaries, None, NOW), [])
        rows[0]["tokens"] = {"in": 3_100_000}
        expensive = console.issues(rows, summaries, None, NOW)
        self.assertEqual(expensive[0]["kind"], "expensive")
        self.assertEqual(expensive[0]["text"], f"3.1M in, 3.1x the {base['model']} median")
        for row in rows:
            row["tokens"] = {"in": 10}
        rows[0]["tokens"] = {"in": 999_999}
        self.assertEqual(console.issues(rows, summaries, None, NOW), [])
        rows[0]["tokens"] = {"in": 1_000_000}
        self.assertEqual(console.issues(rows, summaries, None, NOW)[0]["kind"], "expensive")
        rows[0].update(actual_model="other", tokens={"in": 10_000_000})
        self.assertEqual(console.issues(rows, summaries, None, NOW), [])

    def test_ping_is_cheap_and_reachable_checks_root(self):
        with patch.object(console.Data, "overview", side_effect=AssertionError("ping must not scan sessions")):
            code, _, body = self.request("/api/ping")
        self.assertEqual(code, 200)
        self.assertEqual(
            json.loads(body), {"root": str(self.registry.root), "version": ".".join(map(str, upgrade.version())), "machines": 1}
        )
        for root, expected in ((str(self.registry.root), True), ("other", False)):
            response = PingReply(json.dumps({"root": root, "version": ".".join(map(str, upgrade.version()))}).encode())
            with patch("delegate.web.http.client.HTTPConnection") as connection:
                connection.return_value.getresponse.return_value = response
                self.assertEqual(web.reachable("http://127.0.0.1/", self.registry), expected)
                connection.assert_called_once_with("127.0.0.1", None, timeout=1)
                connection.return_value.request.assert_called_once_with("GET", "/api/ping")

    def test_api_errors_and_origin_guard(self):
        for route in (
            "/api/session",
            "/api/session?id=../bad",
            "/api/session?id=" + "g" * 32,
            "/api/session?id=" + "a" * 32 + "&after=-1",
            "/api/session?id=" + "a" * 32 + "&after=no",
            "/api/session?id=" + "a" * 32 + "&after=",
            "/api/session?id=" + "a" * 32 + "&after=1&after=2",
        ):
            self.assertEqual(self.request(route)[0], 400, route)
        code, _, body = self.request("/api/session?id=" + "a" * 32)
        self.assertEqual((code, json.loads(body)), (404, {"error": "unknown session"}))
        for route in ("/api/ping", "/api/overview", "/api/session", "/", "/assets/app.js"):
            self.assertEqual(self.request(route, Origin="http://evil.test")[0], 403)
            self.assertEqual(self.request(route, Host="evil.test")[0], 403)
        self.assertEqual(self.request("/api/sessions")[0], 404)
        self.assertEqual(self.request("/api/resume", method="POST")[0], 404)

    def test_stop_unchanged_and_validates_body(self):
        origin = "http://127.0.0.1:1234"
        self.assertEqual(self.request("/api/stop", method="POST", body=b"{}")[0], 403)
        for body in (b"{}", b"bad", b"[]", b'{"session":1}', b'{"session":"s","extra":true}', b"x" * 1025):
            self.assertEqual(self.request("/api/stop", method="POST", body=body, Origin=origin)[0], 400)
        with patch("delegate.worker.stop", return_value={"survivors": [], "uncertain": False}) as stopping:
            code, _, body = self.request("/api/stop", method="POST", body=b'{"session":"s"}', Origin=origin)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {"survivors": [], "uncertain": False})
        stopping.assert_called_once_with("s")

    def test_static_types_index_no_store_missing_dist_and_traversal(self):
        dist = self.home / "dist"
        with patch("delegate.web.DIST", dist):
            for route in ("/", "/assets/app.js"):
                code, headers, body = self.request(route)
                self.assertEqual((code, body), (503, b"console not built"))
                self.assertTrue(headers["Content-Type"].startswith("text/plain"))
            (dist / "assets").mkdir(parents=True)
            index = b"<!doctype html><div id=root></div>"
            (dist / "index.html").write_bytes(index)
            for name, content in (("app.js", b"export {}"), ("app.css", b"body{}"), ("image.svg", b"<svg/>")):
                (dist / "assets" / name).write_bytes(content)
            code, headers, body = self.request("/?view=history")
            self.assertEqual((code, body), (200, index))
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["Content-Type"], "text/html")
            self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
            for name, mime in (("app.js", "javascript"), ("app.css", "text/css"), ("image.svg", "image/svg+xml")):
                code, headers, _ = self.request("/assets/" + name)
                self.assertEqual(code, 200)
                self.assertIn(mime, headers["Content-Type"])
            (dist / "assets" / "escape.js").symlink_to(self.brief)
            for route in (
                "/assets/../index.html",
                "/assets/%2e%2e/index.html",
                "/assets/%2e%2e/%2e%2e/brief",
                "/assets/escape.js",
                "/assets/missing.js",
                "/assets/%00.js",
                "/assets/",
                "/brief",
                "/../brief",
            ):
                self.assertEqual(self.request(route)[0], 404, route)

    def test_activity_summary_cache_invalidates_on_mtime_and_size(self):
        directory = self.create()
        self.write_activity(directory, [command("one")])
        with patch("delegate.console.complete_records", wraps=console.complete_records) as reading:
            self.overview()
            self.overview()
            self.assertEqual(reading.call_count, 1)
            path = directory / "activity.jsonl"
            old = path.stat()
            self.write_activity(directory, [command("one"), command("two", "denied")])
            os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))  # size alone also invalidates
            self.assertEqual(self.overview()["rows"][0]["commands"], {"total": 2, "failed": 1})
            self.assertEqual(reading.call_count, 2)

    def test_100_session_poll_performance(self):
        seed = self.create(title="Performance fixture")
        self.registry.update(seed, **session_record(delivered=True))
        self.write_activity(seed, [command(str(i), at=NOW - i, out="output" * 50) for i in range(200)])
        records = {name: json.loads((seed / name).read_text()) for name in ("state.json", "result.json")}
        activity = (seed / "activity.jsonl").read_bytes()
        # The reader benchmark needs 100 records, not 100 repetitions of writer/admission setup.
        for i in range(99):
            directory = self.registry.path(f"{i:032x}")
            directory.mkdir()
            for name, row in records.items():
                (directory / name).write_text(json.dumps(session_record(row, session_id=directory.name)))
            (directory / "activity.jsonl").write_bytes(activity)
        start = time.perf_counter()
        self.assertEqual(len(self.overview()["rows"]), 10)
        cold = time.perf_counter() - start
        with (
            patch("delegate.console.activity", side_effect=AssertionError("unchanged activity must use summaries")),
            patch("io.open", wraps=io.open) as opened,
        ):
            start = time.perf_counter()
            self.assertEqual(len(self.overview()["rows"]), 10)
            warm = time.perf_counter() - start
            self.assertLessEqual(opened.call_count, 40)  # three records per selected result; no full scan
        print(f"Console overview: 100 sessions x 200 commands: cold={cold:.4f}s cached={warm:.4f}s", flush=True)
        self.assertLess(cold, 5)
        self.assertLess(warm, 5)

    def test_slow_snapshot_stamps_completion(self):
        with (
            patch.object(self.registry, "list_all", return_value=[]) as scan,
            patch("delegate.console.time.monotonic", side_effect=[0, 3, 3.1]),
        ):
            self.data.sessions()
            self.data.sessions()
        self.assertEqual(scan.call_count, 1)

    def test_speed_does_not_open_old_finished_transcripts(self):
        row = session_record(ended_at=NOW - 7 * console.DAY - 1, transcript={"path": "old"})
        with patch("delegate.console.turns", side_effect=AssertionError("expired session")):
            self.assertEqual(console.speed([row], NOW), [])
