"""Project any-agent attempt evidence into persisted session records."""

from dataclasses import asdict
from typing import cast

import any_agent as agent
from any_agent.classify import Outcome as Classification
from any_agent.classify import UnsupportedModel

from . import lanes, policy, routing
from .catalog import login_hint
from .records import Outcome, Record, SavedSummary, Session
from .usage import token_counts


def outcome_record(why: Classification | UnsupportedModel, summary: agent.Summary, transition: str) -> Outcome:
    outcome: Outcome = {"reason": why.reason, "detail": why.detail, "source": why.source}
    evidence: Record = {}
    if why.exhaustion != "none":
        outcome["exhaustion"] = why.exhaustion
        transition = why.exhaustion
    if summary.rate_limits:
        evidence["rate_limits"] = [asdict(limit) for limit in summary.rate_limits]
    if transition:
        evidence["transition"] = transition
    if isinstance(why, UnsupportedModel):
        evidence.update(harness=why.harness, upgrade=why.upgrade)
    if evidence:
        outcome["evidence"] = evidence
    return outcome


def attempt_result(
    final: agent.AttemptResult, guard: policy.Filter, version: str, harness: str, lane_name: str = "", transition: str = ""
) -> Session:
    summary, raw = final.summary, final.raw
    why = final.outcome.classification
    if why and why.reason == "secrets" and guard.hit:
        why = why._replace(reason=guard.hit.reason)
    if why and lane_name and why.reason in routing.LIMITS:
        why = why._replace(detail="lane exhausted: " + lane_name)
    version = summary.harness_version or version
    if isinstance(why, UnsupportedModel):
        why = why._replace(
            detail=f"model unsupported by {why.harness} {version or 'unknown'}; upgrade: {why.upgrade}; then retry\n{why.detail}"
        )
    ref_value = summary.res.get("ref")
    used = summary.usage() or agent.Usage()
    has_summary = any(
        (
            summary.text,
            summary.tail,
            summary.rc is not None,
            ref_value,
            used.input is not None,
            used.cached is not None,
            used.output is not None,
        )
    )
    result = Session(
        identity={},
        launch={},
        liveness={"state": final.outcome.state},
        result={
            "outcome": outcome_record(why, summary, transition)
            if why
            else ({"reason": final.outcome.reason, "detail": final.outcome.detail} if final.outcome.reason or transition else None),
            "actual_model": summary.model,
            "actual_effort": summary.effort,
            "harness_version": version,
            "raw_rc": raw.rc if raw else None,
            "stop": raw.stop if raw else None,
            "timed_out": raw.timed_out if raw else False,
            "vendor_ref": ref_value if isinstance(ref_value, str) else None,
            "transcript": {"path": final.transcript.path, "unavailable": final.transcript.reason or None},
            "problems": [f"post-processing failed: {p.error}" for p in final.problems],
            "attempt_problems": [{"stage": p.stage, "type": type(p.error).__name__, "error": str(p.error)} for p in final.problems],
        },
        usage={
            "tokens": token_counts(used),
            "accounting": {
                "usage_incomplete": used.incomplete,
                "cost_usd": summary.cost,
                "cost_source": "harness" if summary.cost is not None else "unknown",
            },
        },
    )

    outcome = result["result"].get("outcome")
    if outcome and outcome["reason"] == "logged_out":
        hint = login_hint(harness, bool(lane_name))
        outcome["detail"] += "; " + hint
        result["result"]["problems"].append(hint)
    if transition and not why:
        outcome = result["result"].get("outcome")
        if outcome is not None:
            outcome["evidence"] = {"transition": transition}
    if has_summary:
        # JSON reads arrays as lists; keep exact landed-write reconciliation stable.
        result["result"]["summary"] = cast(SavedSummary, asdict(summary) | {"rate_limits": [asdict(item) for item in summary.rate_limits]})
    return lanes.safe(result)


def model_effort(harness: agent.Harness, model: str, effort: str) -> str:
    levels = harness.effort_levels(model)
    if levels is None or not effort:
        return effort
    order = ("low", "medium", "high")
    offered = [level for level in order if level in levels]
    if not offered:
        raise ValueError(f"model {model!r} offers no role effort level")
    # Nearest low/medium/high level wins; ties prefer lower effort, never vendor-only levels.
    return min(offered, key=lambda level: abs(order.index(level) - order.index(effort)))
