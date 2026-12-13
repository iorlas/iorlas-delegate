"""Project any-agent attempt evidence into persisted session records."""

from dataclasses import asdict
from typing import cast

import any_agent as agent
from any_agent.classify import UnsupportedModel

from . import policy
from .records import Outcome, SavedSummary, Session
from .registry import token_counts


def attempt_result(final: agent.AttemptResult, guard: policy.Filter, version: str) -> Session:
    summary, raw = final.summary, final.raw
    why = final.outcome.classification
    if why and why.reason == "secrets" and guard.hit:
        why = why._replace(reason=guard.hit.reason)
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
    result: Session = {
        "state": final.outcome.state,
        "outcome": cast(Outcome, why._asdict())
        if why
        else ({"reason": final.outcome.reason, "detail": final.outcome.detail} if final.outcome.reason else None),
        "tokens": token_counts(used),
        "usage_incomplete": used.incomplete,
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
    }

    if has_summary:
        result["summary"] = cast(SavedSummary, asdict(summary))
    return result
