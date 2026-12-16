"""Invocation usage projection and session aggregation; cumulative thread counts are never summed."""

from any_agent import Summary, Usage, sum_usage

from .records import Session, Tokens


def usage(result: Session) -> Usage | None:
    """Read persisted invocation counts; cumulative thread totals are never session usage."""
    return Summary(
        res={"tokens": result["usage"]["tokens"], "usage_incomplete": result["usage"].get("usage_incomplete")}
        if "tokens" in result["usage"]
        else result["result"].get("summary", {}).get("res", {})
    ).usage()


def token_counts(used: Usage) -> Tokens:
    counts = {"in": used.input, "cached": used.cached, "out": used.output}
    return counts | {"reasoning": used.reasoning} if used.reasoning is not None else counts  # reasoning is part of out; absent = unreported


def total_usage(result: Session) -> Usage:
    return sum_usage(usage(attempt) for attempt in result["result"].get("attempts") or [result])
