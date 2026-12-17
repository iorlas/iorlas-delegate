"""Persisted spending and machine-wide admission; no model calls or wall-clock sleeps."""

import os
import subprocess
import sys
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import override
from unittest.mock import patch

import hermetic  # noqa: F401
from hermetic import HANG_CAP, frozen_time
from sessions import session_record
from test_lanes import LaneFixtures, object_at

from delegate import lanes, ledger, limits, routing
from delegate.process import invoke
from delegate.records import Session
from delegate.registry import Registry, Request


class Ledger(LaneFixtures):
    @override
    def setUp(self):
        super().setUp()
        self.clock = frozen_time(datetime(2026, 12, 16, tzinfo=UTC).timestamp())
        context = patch("delegate.ledger.time.time", self.clock.clock)
        context.start()
        self.addCleanup(context.stop)
        object_at(self.value, "lanes", "acme").update(budget_usd=5, period={"monthly": 1})
        self.write()
        self.brief = self.base / "brief"
        self.brief.write_text("synthetic task")
        self.registry = Registry()

    def create(self, parent: str = "test", name: str = "acme") -> tuple[Registry, Path, Request]:
        scoped = Registry(parent)
        request = Request(
            "claude",
            routing.CATALOG["sonnet"][1],
            "",
            str(self.base / name),
            str(self.brief),
            route=name,
            lane_name=name,
            lane_kind="subscription" if name == "personal" else "api_key",
            api_key_env="" if name == "personal" else name.upper() + "_AUTH",
        )
        directory = scoped.create(request)
        return scoped, directory, scoped.request(directory)

    def lane(self) -> lanes.Lane:
        return self.binding(self.base / "acme")[1]

    def fact(self, amount: float | None, parent: str = "test", **fields: object) -> tuple[Registry, Path, Session]:
        scoped, directory, _request = self.create(parent)
        row = session_record(
            scoped.read(directory, "state.json"),
            admitted_at=self.clock.clock(),
            reserved_usd=2,
            cost_usd=amount,
            cost_source="harness" if amount is not None else "unknown",
            state="done",
            **fields,
        )
        scoped.put(directory, "attempt-" + row["liveness"]["attempt_id"] + ".json", row)
        return scoped, directory, row

    def spend(self) -> tuple[Decimal, Decimal, bool]:
        return ledger.spending(self.registry, self.lane(), self.clock.clock())

    def test_all_parents_failed_cancelled_replays_and_result_copies_count_once(self):
        scoped, directory, row = self.fact(0.1, "first")
        self.fact(0.2, "second", stop_requested=True)
        failed = session_record(row, attempt_id="failed", state="failed", cost_usd=0.3)
        scoped.put(directory, "attempt-failed.json", failed)
        scoped.put(directory, "attempt-replay.json", row)
        scoped.put(directory, "result.json", session_record(row, attempts=[row, failed], cost_usd=99))
        self.assertEqual(self.spend(), (Decimal("0.6"), Decimal(0), False))
        self.assertEqual(self.spend(), (Decimal("0.6"), Decimal(0), False))

    def test_period_boundaries_monthly_day_and_short_months(self):
        for now, day, expected in (
            ("2026-12-16", 17, "2026-11-17"),
            ("2026-12-17", 17, "2026-12-17"),
            ("2026-03-01", 31, "2026-02-28"),
            ("2026-01-01", 2, "2025-12-02"),
            ("2028-02-29", 31, "2028-02-29"),
        ):
            stamp = datetime.fromisoformat(now).replace(tzinfo=UTC).timestamp()
            boundary = datetime.fromisoformat(expected).replace(tzinfo=UTC).timestamp()
            self.assertEqual(ledger.period_start(replace(self.lane(), period=day), stamp), boundary)
        self.fact(1)
        self.clock.advance(1)
        self.fact(2, "second")
        since = datetime.fromtimestamp(self.clock.clock(), UTC)
        self.assertEqual(ledger.spending(self.registry, replace(self.lane(), period=since), self.clock.clock())[0], Decimal(2))

    def test_unknown_cost_blocks_zero_is_measured_and_reconciliation_unblocks(self):
        scoped, directory, row = self.fact(None)
        self.assertEqual(self.spend(), (Decimal(0), Decimal(2), True))
        other, path, request = self.create("next")
        with closing(limits.Slots(other, path)) as slots:
            self.assertFalse(slots.acquire(request))
            self.assertIn("lane acme cost unknown; reconcile before admission", slots.error)
        row = session_record(row, cost_usd=0.0, cost_source="harness")
        ledger.settle(scoped, directory, row)
        self.assertEqual(self.spend(), (Decimal(0), Decimal(0), False))
        self.assertEqual(scoped.read(directory, "attempt-" + row["liveness"]["attempt_id"] + ".json")["liveness"]["reserved_usd"], 0)

    def test_reservation_replaced_by_cost_even_before_result_publication(self):
        scoped, directory, request = self.create()
        with closing(limits.Slots(scoped, directory)) as slots:
            self.assertTrue(slots.acquire(request))
            self.assertEqual(self.spend(), (Decimal(0), Decimal(2), False))
            row = session_record(scoped.read(directory, "state.json"), state="stopped", cost_usd=0.5, cost_source="harness")
            ledger.settle(scoped, directory, row)
            self.assertFalse((directory / "result.json").exists())
            self.assertEqual(self.spend(), (Decimal("0.5"), Decimal(0), False))

    def test_crash_and_uncertain_stop_keep_reserves_across_reset(self):
        scoped, directory, request = self.create()
        with closing(limits.Slots(scoped, directory)) as slots:
            self.assertTrue(slots.acquire(request))
        scoped.update(directory, liveness={"state": "unknown"})
        self.clock.advance(40 * 86400)
        self.assertEqual(self.spend(), (Decimal(0), Decimal(2), True))
        row = session_record(scoped.read(directory, "state.json"), cost_usd=1, cost_source="harness")
        ledger.settle(scoped, directory, row)
        self.assertEqual(row["liveness"]["reserved_usd"], 2)
        self.assertEqual(self.spend(), (Decimal(0), Decimal(2), True))

    def test_cancel_while_queued_never_reserves_and_sleep_is_outside_admission_lock(self):
        scoped, directory, request = self.create()

        def cancel(_delay: float) -> None:
            with ledger.locked(scoped):
                scoped.update(directory, liveness={"stop_requested": True})

        with (
            patch(
                "delegate.limits.routing.settings",
                return_value=(dict[str, list[str]](), dict[str, str](), {(request.harness, request.model): ("one", 1)}, dict[str, str]()),
            ),
            patch.object(limits.Slots, "try_slots", return_value=False),
            patch("delegate.limits.time.sleep", side_effect=cancel),
            closing(limits.Slots(scoped, directory)) as slots,
        ):
            self.assertFalse(slots.acquire(request))
        self.assertNotIn("admitted_at", scoped.read(directory, "state.json")["liveness"])
        self.assertEqual(self.spend(), (Decimal(0), Decimal(0), False))

    def test_two_independent_supervisors_race_for_last_admission(self):
        object_at(self.value, "lanes", "acme")["budget_usd"] = 2
        self.write()
        runs = [self.create(parent) for parent in ("first", "second")]
        code = (
            "import sys; from pathlib import Path; from delegate.registry import Registry; "
            "from delegate.limits import Slots; from delegate import ledger; "
            "ledger.time.time=lambda: float(sys.argv[3]); "
            "r=Registry(sys.argv[1]); d=Path(sys.argv[2]); sys.stdin.read(1); "
            "s=Slots(r,d); print(s.acquire(r.request(d)), flush=True); s.close()"
        )
        procs = [
            invoke(
                subprocess.Popen,
                [sys.executable, "-c", code, scoped.parent, str(directory), str(self.clock.clock())],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src")),
                text=True,
            )
            for scoped, directory, _request in runs
        ]
        for proc in procs:
            self.addCleanup(proc.kill if proc.poll() is None else lambda: None)
            if proc.stdin is None:
                self.fail("missing gate")
            proc.stdin.write("x")
            proc.stdin.flush()
        outputs = [proc.communicate(timeout=HANG_CAP) for proc in procs]
        self.assertEqual([proc.returncode for proc in procs], [0, 0], outputs)
        self.assertEqual(sorted(out.strip() for out, _err in outputs), ["False", "True"])
        self.assertEqual(self.spend(), (Decimal(0), Decimal(2), False))

    def test_corrupt_or_conflicting_records_fail_closed_without_diagnostics(self):
        scoped, directory, row = self.fact(1)
        scoped.put(directory, "attempt-copy.json", session_record(row, cost_usd=2))
        with self.assertRaisesRegex(ValueError, "spend accounting unreadable"):
            self.spend()
        (directory / "attempt-copy.json").write_text(self.secret)
        with self.assertRaises(ValueError) as caught:
            self.spend()
        self.assertNotIn(self.secret, str(caught.exception))

    def test_subscription_is_not_admitted_or_counted(self):
        scoped, directory, request = self.create(name="personal")
        with closing(limits.Slots(scoped, directory)) as slots:
            self.assertTrue(slots.acquire(request))
        row = session_record(scoped.read(directory, "state.json"), cost_usd=None, admitted_at=self.clock.clock())
        scoped.put(directory, "attempt-subscription.json", row)
        self.assertNotIn("reserved_usd", scoped.read(directory, "state.json")["liveness"])
        self.assertEqual(self.spend(), (Decimal(0), Decimal(0), False))

    def test_surviving_worker_retains_reserve_despite_reported_cost(self):
        scoped, directory, row = self.fact(1)
        row = session_record(
            row,
            stops=[
                {
                    "survivors": [{"pid": 123, "start": "fixture"}],
                    "waited_s": 0,
                    "reason": "caller",
                    "error": False,
                    "term_sent": True,
                    "term_delivered": True,
                    "kill_sent": True,
                    "kill_delivered": False,
                }
            ],
        )
        ledger.settle(scoped, directory, row)
        self.assertEqual(row["liveness"]["reserved_usd"], 2)
        self.assertEqual(self.spend(), (Decimal(0), Decimal(2), True))

    def test_unlanded_settlement_preserves_the_admission_reserve(self):
        scoped, directory, request = self.create()
        with closing(limits.Slots(scoped, directory)) as slots:
            self.assertTrue(slots.acquire(request))
        row = session_record(scoped.read(directory, "state.json"), cost_usd=1, cost_source="harness", state="done")
        with patch.object(scoped, "put", side_effect=OSError("synthetic write failure")), self.assertRaises(OSError):
            ledger.settle(scoped, directory, row)
        self.assertEqual(self.spend(), (Decimal(0), Decimal(2), False))
        scoped.update(directory, liveness={"state": "unknown"})
        self.assertEqual(self.spend(), (Decimal(0), Decimal(2), True))

    def test_configuration_budget_period_reserve_and_rejected_subscription_caps(self):
        self.value["reserve_usd"] = 0.25
        object_at(self.value, "routes", "acme")["session_cap_usd"] = 3
        object_at(self.value, "lanes", "acme")["period"] = {"since": "2026-12-01T00:00:00Z"}
        self.write()
        config = lanes.load()
        if config is None:
            self.fail("missing configuration")
        self.assertEqual(config.reserve_usd, Decimal("0.25"))
        self.assertEqual(config.session_caps["acme"], Decimal(3))
        for amount in (True, -1, 0, float("nan"), float("inf"), "2"):
            with self.assertRaises(ValueError):
                lanes.dollars(amount)
        for period in ({"monthly": True}, {"monthly": 32}, {"monthly": 1, "since": "x"}, {"since": "2026-01-01"}):
            with self.assertRaises(ValueError):
                lanes.parse_period(period)
        object_at(self.value, "routes", "personal")["session_cap_usd"] = 1
        with self.assertRaisesRegex(ValueError, "subscription"):
            lanes.parse(self.value)
