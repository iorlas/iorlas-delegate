"""Derived API spending: immutable attempt facts plus unresolved admission reservations."""

from __future__ import annotations

import calendar
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from process_lock import ProcessLock

from . import lanes, projects, routing
from .records import Session
from .registry import Registry, Request, observation
from .usage import cost


@contextmanager
def locked(registry: Registry) -> Iterator[None]:
    base = registry.safe(registry.root / "limits")
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    with ProcessLock.acquire_exclusive(base / "admission.lock", timeout=5):
        yield


def period_start(lane: lanes.Lane, now: float) -> float:
    if isinstance(lane.period, datetime):
        return lane.period.timestamp()
    if lane.period is None:
        return 0
    current = datetime.fromtimestamp(now, UTC)
    year, month = current.year, current.month
    day = min(lane.period, calendar.monthrange(year, month)[1])
    if current < datetime(year, month, day, tzinfo=UTC):
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
        day = min(lane.period, calendar.monthrange(year, month)[1])
    return datetime(year, month, day, tzinfo=UTC).timestamp()


def records(registry: Registry) -> tuple[dict[str, Session], list[Session]]:
    """Read every parent directly; corrupt accounting evidence must never silently lower spend."""
    attempts: dict[str, Session] = {}
    states: list[Session] = []
    try:
        for parent in registry.parents():
            scoped = Registry(parent)
            for directory in scoped.directories(scoped.base):
                states.append(scoped.read(directory, "state.json"))
                for path in sorted(directory.glob("attempt-*.json")):
                    row = scoped.read(directory, path.name)
                    key = row["liveness"]["attempt_id"]
                    if key in attempts and attempts[key] != row:
                        raise ValueError("conflicting attempt evidence")
                    attempts[key] = row
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("spend accounting unreadable; reconcile persisted records") from None
    return attempts, states


def uncertain(row: Session) -> bool:
    return row["liveness"].get("state") == "unknown" or any(stop["survivors"] or stop["error"] for stop in row["result"].get("stops", []))


def lane_matches(row: Session, lane: lanes.Lane) -> bool:
    return row["launch"].get("lane_kind") == "api_key" and row["launch"].get("lane_name") == lane.name


def attempt_spend(attempts: dict[str, Session], lane: lanes.Lane, now: float) -> tuple[Decimal, Decimal, int]:
    settled, reserves, unknown = Decimal(0), Decimal(0), 0
    boundary = period_start(lane, now)
    for row in attempts.values():
        live = row["liveness"]
        if not lane_matches(row, lane) or "admitted_at" not in live:
            continue
        amount = cost(row)
        if amount is None or uncertain(row):
            unknown += 1
            reserves += Decimal(str(live.get("reserved_usd", 0)))
        elif live["admitted_at"] >= boundary:
            settled += amount
    return settled, reserves, unknown


def spending(registry: Registry, lane: lanes.Lane, now: float) -> tuple[Decimal, Decimal, bool]:
    attempts, states = records(registry)
    settled, reserves, unknown = balance(attempts, states, lane, now)
    return settled, reserves, bool(unknown)


def balance(attempts: dict[str, Session], states: list[Session], lane: lanes.Lane, now: float) -> tuple[Decimal, Decimal, int]:
    """The console and admission share one accounting derivation and unknown-cost count."""
    settled, reserves, unknown = attempt_spend(attempts, lane, now)
    for row in states:
        live = row["liveness"]
        if not lane_matches(row, lane) or "admitted_at" not in live or live.get("attempt_id") in attempts:
            continue
        # Unsettled work can still spend after a reset; keep its reservation across periods.
        reserves += Decimal(str(live.get("reserved_usd", 0)))
        owner = live.get("supervisor") or live.get("launcher")
        unknown += int(uncertain(row) or observation(owner) != "matching")
    return settled, reserves, unknown


def remaining(registry: Registry, request: Request, config: lanes.Config, exclude: str = "") -> Decimal | None:
    cap = config.session_caps.get(request.route)
    if request.lane_kind != "api_key" or cap is None:
        return None
    attempts, _states = records(registry)
    spent = Decimal(0)
    for key, row in attempts.items():
        if key == exclude:
            continue
        if row["identity"].get("assignment") != request.assignment or not request.assignment:
            continue
        if row["launch"].get("lane_kind") != "api_key" or "admitted_at" not in row["liveness"]:
            continue
        amount = cost(row)
        if amount is None or uncertain(row):
            raise ValueError(f"lane {request.lane_name} cost unknown; reconcile before admission")
        spent += amount
    if spent >= cap:
        raise ValueError(f"lane {request.lane_name} session budget exhausted")
    return cap - spent


def admit(registry: Registry, request: Request, state: Session) -> None:
    lane = projects.admit(request, routing.settings()[3])
    if lane is None or lane.kind != "api_key":
        return
    config = lanes.load()
    if config is None:
        raise ValueError("lane binding changed or removed")
    remaining(registry, request, config)
    if "admitted_at" in state["liveness"]:
        return
    now = time.time()
    settled, reserves, unknown = spending(registry, lane, now)
    if unknown:
        raise ValueError(f"lane {lane.name} cost unknown; reconcile before admission")
    if lane.budget_usd is not None and settled + reserves >= lane.budget_usd:
        raise ValueError(f"lane {lane.name} budget exhausted")
    state["liveness"].update(admitted_at=now, reserved_usd=float(config.reserve_usd))


def settle(registry: Registry, directory: Path, result: Session) -> None:
    """The attempt file atomically replaces its state reservation while admission is excluded."""
    with locked(registry):
        amount = cost(result)
        if amount is not None and not uncertain(result):
            config = lanes.load()
            request = registry.request(directory)
            budget = remaining(registry, request, config, result["liveness"]["attempt_id"]) if config else None
            if budget is not None and amount >= budget:
                result["liveness"]["state"] = "failed"
                result["result"]["outcome"] = {
                    "reason": "budget",
                    "detail": f"lane {request.lane_name} session budget exhausted",
                }
            result["liveness"]["reserved_usd"] = 0
        registry.put(directory, "attempt-" + result["liveness"]["attempt_id"] + ".json", result)
