"""Console response and aggregation shapes; private sets never enter JSON responses."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypedDict

from any_agent.command import CommandReason

from .quota import Reading
from .records import Record, Session, Tokens, Transcript


class ActivitySummary(TypedDict, total=False):
    commands: dict[str, int]
    last_activity_at: float | None
    problems: list[str]
    reasons: set[CommandReason | None]


Counts = TypedDict("Counts", {"in": int | None, "cached": int | None, "out": int | None, "usage_incomplete": bool | None})


class SpendGroup(TypedDict):
    day: str
    role: str
    model: str
    harness: str
    owner_label: str
    sessions: int
    usages: list[Counts]
    unknown_sessions: set[int]


class SpendRow(Counts):
    day: str
    role: str
    model: str
    harness: str
    owner_label: str
    sessions: int
    unknown_sessions: int


class Totals(Counts):
    sessions: int
    unknown_sessions: int
    top_session_tokens: list[int]


class Spend(TypedDict):
    now: float
    days: int
    calendar_days: list[str]
    period_start: float
    rows: list[SpendRow]
    totals: Totals


class ConsoleRow(TypedDict, total=False):
    session_id: str
    parent_id: str
    title: str
    state: str
    host: str
    harness: str
    harness_version: str
    harness_update: Mapping[str, bool | str | None] | None
    model: str
    actual_model: str
    requested: str
    effort: str
    role: str
    created_at: float
    started_at: float | None
    ended_at: float | None
    owner_label: str
    stop_requested: bool
    last_activity_at: float
    usage_incomplete: bool | None
    tokens: Tokens | None
    commands: dict[str, int]
    problems: list[str]
    brief: str
    answer: str
    activity: list[Record]
    next: int
    capped: bool
    transcript: Transcript
    session_dir: str
    turns: list[Record]
    attempts: list[Session]


class Overview(TypedDict):
    now: float
    root: str
    quota: dict[str, Reading] | None
    rows: list[ConsoleRow]
    history_truncated: bool
    history_omitted: int
    speed: list[Record]
    issues: list[Record]
