"""A fake second machine on loopback, with disposable config and no worker processes."""

import http.client
import json
import threading
import time
from typing import cast, override
from unittest.mock import patch

import hermetic
from app_dirs import config_dir
from feed_fixture import FeedFixture
from sessions import session_record
from waiting import HANG_CAP

from delegate import feed, machines, upgrade, web
from delegate import machine_wire as wire
from delegate.records import Record
from delegate.registry import Registry

SID = "a" * 32


class Machines(FeedFixture):
    @override
    def setUp(self):
        super().setUp()
        self.config = config_dir("delegate")
        self.assertTrue(self.config.is_relative_to(hermetic.ROOT))
        self.config.mkdir(parents=True, exist_ok=True)
        self.row_data = self.row(session_id=SID, commands={"total": 0, "failed": 0})
        self.hub = web.Hub(Registry(), 0)
        self.hub.start()
        self.addCleanup(self.hub.close)
        self.machine: Record = {"name": "pix", "port": self.hub.port}
        self.write([self.machine])
        self.enterContext(patch.object(self.hub.data, "overview", return_value={"rows": [self.console_row()]}))

    def write(self, value: object):
        (self.config / "machines.json").write_text(json.dumps(value))

    def console_row(self):
        return {k: v for k, v in self.row_data.items() if k not in {"alert", "section", "tokens", "issues"}} | {"tokens": None}

    def test_same_machine_rows_and_versions_in_both_views(self):
        with patch("delegate.web.feed.snapshot", return_value={"rows": [self.row_data]}) as export:
            pane = machines.merge({"rows": []}, "feed")
            browser = machines.merge({"rows": []}, "overview")
        self.assertTrue(export.call_args.kwargs["local"])
        for result in (pane, browser):
            self.assertEqual(cast(list[Record], result["rows"])[0]["session_id"], "pix~" + SID)
            self.assertTrue(cast(list[Record], result["rows"])[0]["read_only"])
            self.assertEqual(cast(list[Record], result["machines"])[1]["status"], "ok")
            self.assertEqual(cast(list[Record], result["machines"])[1]["version"], ".".join(map(str, upgrade.version())))
        with patch("delegate.feed.machines.merge", return_value=pane):
            snapshot = feed.snapshot()
        self.assertEqual(cast(list[Record], snapshot["rows"])[0]["machine"], "pix")

    def test_remote_detail_and_tail_never_locate_local_pid(self):
        detail = self.console_row() | {
            "brief": "remote brief",
            "answer": "remote answer",
            "session_dir": "/remote",
            "activity": [],
            "turns": [],
            "attempts": [],
            "transcript": {},
            "next": 0,
        }
        tail: Record = {"items": [], "prompt": {"text": "pix", "next": None}, "answer": {"text": "", "next": None}, "earlier": None}
        with patch.object(self.hub.data, "session", return_value=detail) as remote:
            value = machines.detail("pix~" + SID, "/api/session", {"after": 3})
            self.assertEqual(cast(Record, value)["session_id"], "pix~" + SID)
            remote.assert_called_once_with(SID, 3)
        with patch("delegate.web.feed.tail", return_value=tail):
            self.assertEqual(machines.detail("pix~" + SID, "/api/tail", {}), tail)
        with patch("delegate.machines.detail", return_value=tail), patch("delegate.feed.Registry") as registry:
            self.assertEqual(feed.tail("pix~" + SID), tail)
            registry.assert_not_called()

    def test_remote_stop_is_rejected_even_with_local_id_collision(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.hub.port, timeout=1)
        self.addCleanup(connection.close)
        with patch("delegate.web.worker.stop") as stop:
            connection.request(
                "POST", "/api/stop", json.dumps({"session": "pix~" + SID}), {"Origin": self.hub.origin, "Content-Type": "application/json"}
            )
            response = connection.getresponse()
            self.assertEqual(response.status, 400)
            response.read()
            stop.assert_not_called()

    def test_old_mismatch_and_offline_are_visible(self):
        with patch("delegate.machines.read", return_value={"version": "0.0.1"}):
            self.assertEqual(cast(list[Record], machines.merge({"rows": []}, "feed")["machines"])[1]["status"], "too old")
        with patch("delegate.machines.read", side_effect=[{"version": "0.0.1", "machines": 1}, {"rows": [self.row_data]}]):
            self.assertEqual(cast(list[Record], machines.merge({"rows": []}, "feed")["machines"])[1]["status"], "version mismatch")
        self.hub.close()
        start = time.monotonic()
        result = machines.merge({"rows": []}, "feed")
        self.assertEqual(cast(list[Record], result["machines"])[1]["status"], "no answer")
        self.assertLess(time.monotonic() - start, 1)

    def test_live_but_silent_machine_has_a_short_deadline(self):
        def stall(*args: object) -> None:
            time.sleep(0.6)

        with patch.object(web.Handler, "reply", side_effect=stall), patch.object(machines, "TOTAL_SECONDS", 0.15):
            start = time.monotonic()
            result = machines.merge({"rows": []}, "feed")
            self.assertLess(time.monotonic() - start, 1)
            self.assertEqual(cast(list[Record], result["machines"])[1]["status"], "no answer")

    def test_bad_shape_and_large_data_are_not_empty_success(self):
        for rows in (
            [{"session_id": SID}],
            [dict(self.row_data, tokens={"in": "bad"})],
            [dict(self.row_data, title=list[str]())],
            [dict(self.row_data, state=list[str]())],
            [None],
        ):
            with patch("delegate.web.feed.snapshot", return_value={"rows": rows}):
                result = machines.merge({"rows": []}, "feed")
            self.assertEqual(cast(list[Record], result["machines"])[1]["dropped"], 1)
            self.assertEqual(cast(list[Record], result["machines"])[1]["status"], "ok · 1 rows dropped · 0 rows omitted")
        for value in ("x" * 64001, [[[[[[[[[[[[[1]]]]]]]]]]]]], float("nan"), 10**400):
            with self.assertRaises(ValueError):
                wire.sanitize(value)

        def oversized(handler: web.Handler, path: str, query: dict[str, list[str]]) -> None:
            handler.reply(200, {"rows": [], "huge": "x" * wire.BOUND})

        with patch.object(web.Handler, "machine", oversized):
            self.assertEqual(cast(list[Record], machines.merge({"rows": []}, "feed")["machines"])[1]["status"], "no answer")

    def test_control_characters_are_sanitized_in_remote_detail(self):
        detail = self.console_row() | {
            "brief": "remote",
            "answer": "\x1b[31mred\x1b[0m\x00\x07 answer",
            "session_dir": "/remote",
            "activity": [{"k": "command", "t": "echo hi", "n": 1, "at": 1, "o": "\x1b[32mok\x1b[0m\x00"}],
            "turns": [],
            "attempts": [],
            "transcript": {},
            "next": 2,
        }
        with patch.object(self.hub.data, "session", return_value=detail):
            result = cast(Record, machines.detail("pix~" + SID, "/api/session", {}))
        self.assertEqual(result["answer"], "red answer")
        self.assertEqual(cast(list[Record], result["activity"])[0]["o"], "ok")

    def test_export_bounds_bytes_rows_and_preserves_active_rows(self):
        ended = [dict(self.row_data, session_id=f"{i:032x}", title="x" * 12000) for i in range(2200)]
        active = dict(self.row_data, session_id="f" * 32, state="running")
        payload = {"rows": [*ended, active, {"session_id": SID, "state": "running", "created_at": self.now}]}
        with patch("delegate.web.feed.snapshot", return_value=payload):
            exported = machines.read(self.machine, "/api/machine?view=feed", rows=True)
            result = machines.merge({"rows": []}, "feed")
        self.assertLessEqual(len(json.dumps(exported).encode()), wire.BOUND)
        self.assertLessEqual(len(cast(list[Record], exported["rows"])), wire.ROW_LIMIT)
        self.assertEqual(cast(list[Record], exported["rows"])[0]["session_id"], active["session_id"])
        self.assertEqual(cast(list[Record], result["machines"])[1]["dropped"], 1)
        self.assertGreater(cast(int, exported["omitted"]), 0)

    def test_projection_is_capped_before_work_with_active_sessions_first(self):
        records = [session_record(state="done", created_at=float(i)) for i in range(wire.ROW_LIMIT + 100)]
        active = session_record(state="running", created_at=0.0)
        sampled, omitted = wire.sample([*records, active])
        self.assertEqual(len(sampled), wire.ROW_LIMIT)
        self.assertIs(sampled[0], active)
        self.assertEqual(omitted, 101)

    def test_one_bad_row_does_not_hide_other_rows_from_a_peer(self):
        payload = {"rows": [self.row_data, {"session_id": SID}]}

        def malformed(handler: web.Handler, path: str, query: dict[str, list[str]]) -> None:
            handler.reply(200, payload)

        with patch.object(web.Handler, "machine", malformed):
            result = machines.merge({"rows": []}, "feed")
        self.assertEqual(len(cast(list[Record], result["rows"])), 1)
        self.assertEqual(cast(list[Record], result["machines"])[1]["dropped"], 1)

    def test_dead_machines_are_fetched_in_parallel(self):
        self.write([{"name": name, "port": 50000 + i} for i, name in enumerate(("one", "two", "three"))])

        barrier = threading.Barrier(3)

        def refuse(machine: Record, path: str, **kwargs: object) -> Record:
            barrier.wait(timeout=HANG_CAP)
            raise ConnectionRefusedError("fixture")

        with patch("delegate.machines.read", side_effect=refuse):
            result = machines.merge({"rows": []}, "feed")
        self.assertTrue(all(s["status"] == "no answer" for s in cast(list[Record], result["machines"])[1:]))

    def test_slow_snapshot_is_not_mistaken_for_a_dead_machine(self):
        def snapshot(**kwargs: object) -> Record:
            time.sleep(0.6)
            return {"rows": [self.row_data]}

        with patch("delegate.web.feed.snapshot", side_effect=snapshot):
            result = machines.merge({"rows": []}, "feed")
        self.assertEqual(cast(list[Record], result["machines"])[1]["status"], "ok")

    def test_config_and_persistent_fixed_port(self):
        (self.config / "console.json").write_text('{"port":57392}')
        with patch("delegate.web.saved", return_value={"port": 54321, "moved_from": 57392}):
            self.assertEqual(web.Hub(Registry()).port, 57392)
        for value in ([self.machine, self.machine], [{"name": "local", "port": 123}], [{"name": "pix", "port": True}], dict[str, object]()):
            self.write(value)
            with self.assertRaises(ValueError):
                machines.config()
        (self.config / "machines.json").unlink()
        self.assertEqual(machines.merge({"rows": []}, "feed"), {"rows": []})
