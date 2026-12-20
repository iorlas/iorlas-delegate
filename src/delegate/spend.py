"""Rolling invocation spend and actionable waste; no transcript or credential reads."""

from collections import defaultdict
from statistics import median
from typing import cast

from . import catalog
from .records import Record

Metrics = dict[str, float | None]


def tokens(r: Record) -> dict[str, int | None]:
    return cast(dict[str, int | None], r["tokens"])


def family(r: Record) -> str:
    model = str(next((r.get(k) for k in ("actual_model", "model", "requested") if r.get(k) and r[k] != "default"), "unknown")).lower()
    return next((alias for alias in catalog.MODELS.get(str(r["harness"]), {}) if alias in model), model)


def harness(r: Record) -> str:
    return catalog.CAPACITY_SOURCES.get(str(r["harness"]), str(r["harness"] or "other"))


def metrics(rows: list[Record]) -> Metrics:
    known = [tokens(r) for r in rows if tokens(r).get("in") is not None]
    fresh = [max(0, (t.get("in") or 0) - (t.get("cached") or 0)) for t in known]
    output = sum(tokens(r).get("out") or 0 for r in rows)
    eligible = [t for t in known if (t.get("in") or 0) >= 200000]
    incoming = sum(t.get("in") or 0 for t in eligible)
    commands = [cast(dict[str, int], r["commands"]) for r in rows if r.get("commands") is not None]
    total = sum(c["total"] for c in commands)
    return Metrics(
        runs=len(rows),
        fresh=sum(fresh),
        out=output,
        new=sum(fresh) + output,
        hit=100 * sum(min(t.get("cached") or 0, t.get("in") or 0) for t in eligible) / incoming if incoming else None,
        median_fresh=median(fresh) if fresh else None,
        new_per_run=(sum(fresh) + output) / len(rows) if rows else 0,
        **({"failure_pct": 100 * sum(c["failed"] for c in commands) / total} if total else {}),
        commands_known=len(commands),
    )


def cache_level(day: Metrics, week: Metrics, peak: int) -> int:
    hit, failure = day["hit"], day.get("failure_pct")
    ratio = (day["new_per_run"] or 0) / week["new_per_run"] if week["new_per_run"] else 0
    if (hit is not None and hit < 80) or ratio > 2.5 or peak > 400000:
        return 2
    return int((hit is not None and hit < 90) or ratio > 1.5 or (failure is not None and failure >= 15))


def amount(value: float) -> str:
    return f"{value / 1000000:.1f}M" if value >= 1000000 else f"{value / 1000:.0f}k" if value >= 1000 else f"{value:g}"


def metric_text(m: Metrics) -> str:
    hit = "n/a" if m["hit"] is None else f"{m['hit']:.0f}%"
    return f"{amount(m['new'] or 0)} new · {hit} cached"


def waste(rows: list[Record], day: Metrics, now: float, siblings: list[Record]) -> list[Record]:
    flags: dict[str, list[str]] = defaultdict(list)
    micro: dict[str, list[str]] = defaultdict(list)
    usual = metrics(rows)["median_fresh"]
    recent = [r for r in rows if 0 <= now - cast(float, r["created_at"] or 0) <= 86400]
    for r in recent:
        t, sid = tokens(r), str(r["session_id"])
        fresh = max(0, (t.get("in") or 0) - (t.get("cached") or 0))
        start, end = cast(float | None, r["started_at"]), cast(float | None, r["ended_at"])
        premium = family(r) in catalog.PREMIUM_MODELS.get(str(r["harness"]), ())
        if premium and start is not None and end is not None and 0 <= end - start < 120 and t.get("out") is not None and t["out"] < 1000:
            micro[family(r)].append(sid)
        if fresh > 150000 and usual is not None and fresh > 3 * usual:
            flags["heavy_read"].append(sid)
        if (t.get("in") or 0) >= 1000000 and (t.get("cached") or 0) / (t["in"] or 1) < 0.85:
            flags["cache_break"].append(sid)
        c = cast(dict[str, int], r.get("commands") or {})
        if c.get("total") and c.get("failed", 0) / c["total"] >= 0.25:
            flags["command_failure"].append(sid)
        if fresh > 60000 and start is not None and warm_sibling(r, siblings, start):
            flags["cold_start"].append(sid)
    flags["micro"] = [sid for ids in micro.values() if len(ids) >= 3 for sid in ids]
    if (day.get("failure_pct") or 0) >= 15:
        flags["command_failure"] = [str(r["session_id"]) for r in recent if cast(dict[str, int], r.get("commands") or {}).get("failed")]
    actions = {
        "micro": "Premium micro-runs: batch tasks or resume.",
        "cold_start": "Cold start on a warm workstream (title heuristic): resume the sibling.",
        "command_failure": "Command-failure tax: fix the brief and AGENTS.md.",
        "heavy_read": "Heavy read: name files and lines in the brief.",
        "cache_break": "Cache break: check prompt-prefix changes or idle gaps; resume.",
    }
    return [{"kind": k, "harness": harness(rows[0]), "text": actions[k], "session_ids": ids} for k, ids in flags.items() if ids]


def warm_sibling(r: Record, rows: list[Record], start: float) -> bool:
    title = str(r["title"]).lower().split()
    for sibling in rows:
        end = cast(float | None, sibling["ended_at"])
        if sibling is r or not title or end is None or not 0 <= start - end < 3600:
            continue
        other = str(sibling["title"]).lower().split()
        similar = len(set(title) & set(other)) / max(len(set(title) | set(other)), 1) >= 0.6
        if title == other or (r["parent_id"] and r["parent_id"] == sibling["parent_id"] and similar):
            return True
    return False


def breakdown(rows: list[Record], now: float, name: str) -> Record:
    day = [r for r in rows if now - cast(float, r["created_at"] or 0) <= 86400]
    d, w = metrics(day), metrics(rows)
    peak = max((max(0, (tokens(r).get("in") or 0) - (tokens(r).get("cached") or 0)) for r in day), default=0)
    level = cache_level(d, w, peak)
    ratio = (d["new_per_run"] or 0) / w["new_per_run"] if w["new_per_run"] else 0
    reason = f"{name.capitalize()} re-reading: {amount(d['new_per_run'] or 0)} new per run, {ratio:.1f}x usual"
    if peak > 400000:
        reason = f"{name.capitalize()} heavy read: {amount(peak)} fresh; fix the brief"
    elif ratio <= 1.5:
        reason = (
            f"{name.capitalize()} commands failed: {d.get('failure_pct', 0):.0f}%; fix the brief"
            if (d.get("failure_pct") or 0) >= 15
            else f"{name.capitalize()} cache: {metric_text(d)}; resume the workstream"
        )
    return {"day": d, "week": w, "level": level, "reason": reason, "pair": metric_text(d)}


def table(name: str, m: Metrics) -> str:
    middle = "n/a" if m["median_fresh"] is None else amount(m["median_fresh"])
    failed = f" · {m['failure_pct']:.0f}% failed" if "failure_pct" in m else " · command counts absent"
    partial = " · command counts partial" if "failure_pct" in m and (m["commands_known"] or 0) < (m["runs"] or 0) else ""
    return f"{name}: {m['runs']} runs · {metric_text(m)} · {middle} median fresh{failed}{partial}"


def spend(rows: list[Record], now: float) -> Record:
    week = [r for r in rows if 0 <= now - cast(float, r["created_at"] or 0) <= 604800]
    result = breakdown(week, now, "All")
    lanes: list[Record] = []
    for name in sorted({harness(r) for r in week}):
        history = [r for r in week if harness(r) == name]
        lane = breakdown(history, now, name)
        models = [
            {"model": model, **breakdown([r for r in history if family(r) == model], now, model)}
            for model in sorted({family(r) for r in history})
        ]
        worst = max([lane, *models], key=lambda m: cast(int, m["level"]))
        detail = [table(window, cast(Metrics, lane[key])) for key, window in (("day", "24h"), ("week", "7d"))]
        if len(models) > 1:
            detail += [
                table(f"{m['model']} {window}", cast(Metrics, m[key])) for m in models for key, window in (("day", "24h"), ("week", "7d"))
            ]
        lanes.append(
            {
                **lane,
                "harness": name,
                "models": models,
                "level": worst["level"],
                "reason": worst["reason"],
                "flags": waste(history, cast(Metrics, lane["day"]), now, week),
                "detail": detail,
            }
        )
    daily, weekly = cast(Metrics, result["day"]), cast(Metrics, result["week"])
    return {
        **result,
        "harnesses": lanes,
        "new": daily["new"],
        "hit": daily["hit"],
        "new_per_run": weekly["new_per_run"],
        "level": max((cast(int, lane["level"]) for lane in lanes), default=0),
        "note": "Failure % uses recorded commands. Standing cost: cold starts pay setup input; trim AGENTS.md and tool descriptions.",
    }
