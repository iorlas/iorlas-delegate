"""Lane spend projections use synthetic configuration, immutable attempts and an injected clock."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import cast, override
from unittest.mock import Mock, patch

import hermetic  # noqa: F401
from hermetic import frozen_time
from sessions import session_record
from test_lanes import LaneFixtures, object_at

from delegate import console, ledger
from delegate.records import Record, Session
from delegate.registry import Registry, Request


class ConsoleLanes(LaneFixtures):
    @override
    def setUp(self):
        super().setUp()
        self.clock = frozen_time(datetime(2026, 12, 16, 12, tzinfo=UTC).timestamp())
        object_at(self.value, "lanes", "acme").update(budget_usd=5, period={"monthly": 1})
        self.write()
        self.brief = self.base / "brief"
        self.brief.write_text("synthetic console task")
        self.registry = Registry("test")
        self.data = console.Data(self.registry)
        for name, value in (
            ("delegate.console.time.time", self.clock.clock),
            ("delegate.ledger.observation", Mock(return_value="matching")),
        ):
            context = patch(name, value)
            context.start()
            self.addCleanup(context.stop)

    def fact(self, amount: float | None, lane: str = "acme", parent: str = "test", **fields: object) -> tuple[Registry, Path, Session]:
        scoped = Registry(parent)
        directory = scoped.create(
            Request(
                "claude",
                "model",
                "",
                str(self.base),
                str(self.brief),
                route=lane,
                lane_name=lane,
                lane_kind="subscription" if lane == "personal" else "api_key",
            )
        )
        row = session_record(
            scoped.read(directory, "state.json"),
            created_at=self.clock.clock(),
            admitted_at=self.clock.clock(),
            state="done",
            reserved_usd=2,
            cost_usd=amount,
            cost_source="harness" if amount is not None else "unknown",
        )
        row = session_record(row, **fields)
        scoped.put(directory, "state.json", row)
        scoped.put(directory, "attempt-" + row["liveness"]["attempt_id"] + ".json", row)
        return scoped, directory, row

    def spend(self) -> Record:
        return cast(Record, self.data.spend(7))

    def rows(self) -> dict[str, Record]:
        return {str(row["name"]): row for row in cast(list[Record], self.spend()["lanes"])}

    def test_period_spend_all_parents_duplicates_and_window_memberships(self):
        scoped, directory, row = self.fact(0.1)
        scoped.put(directory, "attempt-copy.json", row)
        self.fact(0.2, parent="other")
        self.fact(0.3, admitted_at=datetime(2026, 12, 2, tzinfo=UTC).timestamp())
        self.fact(9, admitted_at=datetime(2026, 11, 30, tzinfo=UTC).timestamp())
        self.fact(1, lane="beta", admitted_at=self.clock.clock() - 20 * 86400)
        self.fact(1, lane="gamma", admitted_at=self.clock.clock() + 1)
        with patch("delegate.lanes.launch_env", side_effect=AssertionError("console must not resolve credentials")):
            rows = self.rows()
        self.assertEqual(set(rows), {"acme"})
        self.assertEqual(
            rows["acme"],
            {
                "name": "acme",
                "kind": "api_key",
                "spent_usd": 0.6,
                "reserve_usd": 0.0,
                "budget_usd": 5.0,
                "sessions": 2,
                "unknown_costs": 0,
                "exhausted_until": None,
                "transitions": [],
            },
        )
        config = self.binding(self.base / "acme")[1]
        self.assertEqual(rows["acme"]["spent_usd"], float(ledger.spending(self.registry, config, self.clock.clock())[0]))

    def test_unreported_and_running_reserves_survive_resets_and_zero_is_measured(self):
        self.fact(0)
        self.fact(None, admitted_at=self.clock.clock() - 40 * 86400)
        scoped, directory, row = self.fact(None)
        scoped.file(directory, "attempt-" + row["liveness"]["attempt_id"] + ".json").unlink()
        scoped.put(directory, "state.json", session_record(row, state="running"))
        self.assertEqual(self.rows()["acme"]["reserve_usd"], 4.0)
        self.assertEqual(self.rows()["acme"]["unknown_costs"], 1)
        self.assertEqual(self.rows()["acme"]["spent_usd"], 0.0)
        with patch("delegate.ledger.observation", return_value="gone"):
            self.assertEqual(self.rows()["acme"]["unknown_costs"], 2)

    def test_subscription_resets_and_only_typed_window_exhaustion_is_displayed(self):
        now = self.clock.clock()
        outcome: Record = {
            "reason": "rate_limited",
            "exhaustion": "window_exhausted",
            "evidence": {
                "rate_limits": [
                    {"exhausted": True, "resets_at": now + 60},
                    {"exhausted": True, "resets_at": now + 120},
                    {"exhausted": False, "resets_at": now + 999},
                ]
            },
        }
        self.fact(None, "personal", outcome=outcome)
        row = self.rows()["personal"]
        self.assertEqual((row["spent_usd"], row["budget_usd"], row["unknown_costs"]), (None, None, 0))
        self.assertEqual(row["exhausted_until"], now + 120)
        self.clock.advance(120)
        self.assertIsNone(self.rows()["personal"]["exhausted_until"])
        for exhaustion in ("none", "credit_exhausted"):
            self.fact(
                0,
                outcome={
                    **outcome,
                    "exhaustion": exhaustion,
                    "evidence": {"rate_limits": [{"exhausted": True, "resets_at": self.clock.clock() + 1000}]},
                },
            )
            self.assertIsNone(self.rows()["acme"]["exhausted_until"])

    def test_transitions_group_by_route_and_reason_and_sessions_count_once(self):
        scoped, directory, row = self.fact(0, outcome={"reason": "admission", "evidence": {"transition": "spent_usd"}})
        for identifier, reason, route in (
            ("repeat", "spent_usd", "acme"),
            ("window", "window_exhausted", "acme"),
            ("credit", "credit_exhausted", "shared"),
            ("ignore", "unavailable", "acme"),
        ):
            attempt = session_record(
                row, attempt_id=identifier, route=route, outcome={"reason": "admission", "evidence": {"transition": reason}}
            )
            scoped.put(directory, "attempt-" + identifier + ".json", attempt)
        lane = self.rows()["acme"]
        self.assertEqual(lane["sessions"], 1)
        self.assertEqual(
            lane["transitions"],
            [
                {"route": "acme", "reason": "spent_usd", "count": 2},
                {"route": "acme", "reason": "window_exhausted", "count": 1},
                {"route": "shared", "reason": "credit_exhausted", "count": 1},
            ],
        )

    def test_synthetic_secret_and_credential_source_never_enter_spend_payload(self):
        self.fact(1)
        with patch.dict(os.environ, ACME_AUTH=self.secret):
            payload = json.dumps(self.spend())
        for forbidden in (self.secret, "ACME_AUTH", "credential", "api_key_env"):
            self.assertNotIn(forbidden, payload)
        self.config.write_text(self.secret)
        payload = json.dumps(self.spend())
        self.assertNotIn(self.secret, payload)
        self.assertIn("Invalid lanes.json configuration.", payload)

    def test_corrupt_ledger_reports_unavailable_instead_of_zero_spend(self):
        scoped, directory, _row = self.fact(1)
        scoped.file(directory, "attempt-broken.json").write_text("not JSON")
        result = self.spend()
        self.assertEqual(result["lanes"], [])
        self.assertEqual(result["lanes_error"], "Lane accounting unreadable; reconcile persisted records.")
