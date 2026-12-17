"""Ordered lane admission and retries, derived solely from the spend ledger's records."""

from __future__ import annotations

import time
from dataclasses import replace
from typing import cast

from . import lanes, ledger, projects, routing
from .records import Record, Session
from .registry import Registry, Request


def failure(config: lanes.Config, name: str, why: str) -> ValueError:
    names = ", ".join(step.lane for step in config.routes[name])
    return ValueError(f"route {name} ({names}): {why}")


def exhaustion(row: Session, lane: lanes.Lane, now: float, session: str) -> str:
    if row["launch"].get("lane_name") != lane.name:
        return ""
    outcome = row["result"].get("outcome") or {}
    reason = outcome.get("exhaustion", "none")
    if reason not in ("window_exhausted", "credit_exhausted"):
        return ""
    if reason == "credit_exhausted" and lane.kind == "api_key" and lane.period is not None:
        at = row["liveness"].get("admitted_at", row["liveness"].get("ended_at") or 0)
        return reason if at >= ledger.period_start(lane, now) else ""
    limits = cast(list[Record], outcome.get("evidence", {}).get("rate_limits", []))
    limits = [limit for limit in limits if limit.get("exhausted") is True]
    if any(isinstance(limit.get("resets_at"), (float, int)) and cast(float, limit["resets_at"]) > now for limit in limits):
        return reason
    # An expired reset is authoritative; absent resets suppress only this session.
    if not limits or any(limit.get("resets_at") is None for limit in limits):
        return reason if session and row["identity"].get("session_id") == session else ""
    return ""


def stopped(registry: Registry, config: lanes.Config, step: lanes.Step, now: float, session: str) -> str:
    lane = config.lanes[step.lane]
    if lane.kind == "api_key":
        settled, reserves, unknown = ledger.spending(registry, lane, now)
        if unknown:
            raise ValueError(f"lane {lane.name} cost unknown; reconcile before admission")
        if any(cap is not None and settled + reserves >= cap for cap in (step.spent_usd, lane.budget_usd)):
            return "spent_usd"
    attempts, _states = ledger.records(registry)
    for row in attempts.values():
        reason = exhaustion(row, lane, now, session)
        if reason:
            return reason
    return ""


def choose(registry: Registry, request: Request, session: str = "", after: str = "") -> tuple[Request, str]:
    config = lanes.load()
    rule = projects.select(request.cwd, config)
    if config is None or rule is None or not rule.route:
        return request, ""
    name = rule.route
    steps = config.routes[name]
    start = next((i + 1 for i, step in enumerate(steps) if step.lane == after), 0)
    try:
        reason = stopped(registry, config, steps[start - 1], time.time(), session) if start else ""
    except ValueError as exc:
        raise failure(config, name, str(exc)) from None
    for step in steps[start:]:
        try:
            stop = stopped(registry, config, step, time.time(), session)
            if stop:
                reason = stop
                continue
            lane = config.lanes[step.lane]
            if lane.name == request.lane_name and request.model:
                return request, reason  # This bound model is checked again immediately before launch.
            candidates = routing.select(request.role, selector=request.requested, lane=lane, cwd=request.cwd)
        except ValueError as exc:
            raise failure(config, name, str(exc)) from None
        bound = replace(
            request,
            harness=lane.harness,
            route=name,
            lane_name=lane.name,
            lane_kind=lane.kind,
            api_key_env=lane.env,
        )
        return replace(routing.apply(bound, candidates[0]), fallback=()), reason
    raise failure(config, name, reason or "no remaining admissible step")


def admission(registry: Registry, request: Request, state: Session) -> Request:
    """Called inside the admission lock; resumes retain their original binding."""
    if not request.lane_name or "admitted_at" in state["liveness"]:
        return request
    projects.admit(request, routing.settings()[3])
    if request.resume:
        config = lanes.load()
        if config is None:
            raise ValueError("lane configuration removed before resume admission")
        step = next(step for step in config.routes[request.route] if step.lane == request.lane_name)
        reason = stopped(registry, config, step, time.time(), state["identity"]["session_id"])
        if reason:
            raise failure(config, request.route, request.lane_name + ": " + reason)
        return request
    attempts, _states = ledger.records(registry)
    prior = [row for row in attempts.values() if row["identity"].get("session_id") == state["identity"]["session_id"]]
    config = lanes.load()
    if config is None:
        raise ValueError("lane configuration removed before admission")
    tried = {row["launch"]["lane_name"] for row in prior}
    after = next((step.lane for step in reversed(config.routes[request.route]) if step.lane in tried), "")
    selected, reason = choose(registry, request, state["identity"]["session_id"], after)
    state["launch"].update(
        harness=selected.harness,
        model=selected.model,
        effort=selected.effort,
        lane_name=selected.lane_name,
        lane_kind=selected.lane_kind,
        fallback=[],
    )
    if reason:
        state["result"]["outcome"] = {"reason": "admission", "evidence": {"transition": reason}}
    return selected


def retry(registry: Registry, request: Request, result: Session) -> Request | None:
    if request.requested or request.resume:
        return None
    outcome = result["result"].get("outcome") or {}
    if request.lane_name:
        if outcome.get("exhaustion") not in ("window_exhausted", "credit_exhausted"):
            return None
        projects.admit(request, routing.settings()[3])
        return choose(registry, request, result["identity"]["session_id"], request.lane_name)[0]
    if request.fallback and outcome.get("reason") in routing.LIMITS | {"unavailable"}:
        rule = projects.select(request.cwd, lanes.load())
        overrides = routing.settings()[3]
        reasons: list[str] = []
        for index, pair in enumerate(request.fallback):
            try:
                projects.check(rule, request.role, pair, False, None, overrides)
            except ValueError as exc:
                reasons.append(str(exc))
                continue
            return replace(routing.apply(request, pair), fallback=request.fallback[index + 1 :])
        raise ValueError("no admissible fallback; " + "; ".join(reasons))
    return None
