"""Invocation usage projection and session aggregation; cumulative thread counts are never summed."""

from decimal import Decimal

from any_agent import Summary, Usage, sum_usage

from .records import Session, Tokens


def usage(result: Session) -> Usage | None:
    """Read persisted invocation counts; cumulative thread totals are never session usage."""
    marker = result["usage"].get("accounting", {}).get("usage_incomplete")
    return Summary(
        res={"tokens": result["usage"]["tokens"], "usage_incomplete": marker if isinstance(marker, bool) else None}
        if "tokens" in result["usage"]
        else result["result"].get("summary", {}).get("res", {})
    ).usage()


def token_counts(used: Usage) -> Tokens:
    counts = {"in": used.input, "cached": used.cached, "out": used.output}
    return counts | {"reasoning": used.reasoning} if used.reasoning is not None else counts  # reasoning is part of out; absent = unreported


def total_usage(result: Session) -> Usage:
    return sum_usage(usage(attempt) for attempt in result["result"].get("attempts") or [result])


def cost(row: Session) -> Decimal | None:
    accounting = row["usage"].get("accounting", {})
    value = accounting.get("cost_usd")
    if accounting.get("cost_source") != "harness" or type(value) not in (int, float):
        return None
    amount = Decimal(str(value))
    return amount if amount.is_finite() and amount >= 0 else None


def total_cost(result: Session) -> float | None:
    amounts = [cost(row) for row in result["result"].get("attempts") or [result]]
    return None if None in amounts else float(sum((amount for amount in amounts if amount is not None), Decimal(0)))
