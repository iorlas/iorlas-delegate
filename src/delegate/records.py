"""Persisted registry shapes; arbitrary event payloads remain object-valued maps."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TypedDict

type Json = Mapping[str, Json] | Sequence[Json] | str | int | float | bool | None

Record = dict[str, object]
Tokens = dict[str, int | None]


class Outcome(TypedDict, total=False):
    reason: str
    detail: str
    source: str


class Transcript(TypedDict, total=False):
    path: str | None
    unavailable: str | None


class SavedSummary(TypedDict, total=False):
    text: str
    res: dict[str, Json]
    rc: int | None
    tail: str
    model: str
    effort: str
    harness_version: str
    vendor: str
    stderr: str
    work: bool
    check: bool
    stands: bool
    warnings: list[str]
    data: Json
    facts: dict[str, Json]
    cost: float
    harness: str


class ProcessIdentity(TypedDict):
    pid: int
    pgid: int
    start: str
    boot: str


class Survivor(TypedDict):
    pid: int
    start: str | None


class StopReport(TypedDict):
    survivors: list[Survivor]
    waited_s: float
    reason: str
    error: bool
    term_sent: bool
    term_delivered: bool
    kill_sent: bool
    kill_delivered: bool


class Session(TypedDict, total=False):
    session_id: str
    attempt_id: str
    parent_id: str
    host: str
    host_session_id: str | None
    state: str
    harness: str
    model: str
    effort: str
    cwd: str
    brief: str
    title: str
    owner: str
    role: str
    requested: str
    requested_model: str
    requested_effort: str
    actual_model: str
    actual_effort: str
    vendor_ref: str | None
    created_at: float
    started_at: float | None
    ended_at: float | None
    interrupted_at: float
    updated_at: float
    dead_since: float
    launcher: ProcessIdentity | None
    supervisor: ProcessIdentity | None
    worker: ProcessIdentity | None
    stop_requested: bool
    launch_error: str
    resumed_by: str
    session_dir: str
    reported: bool
    answer_preview: str
    full_answer: str | None
    transcript: Transcript
    outcome: Outcome | None
    summary: SavedSummary
    tokens: Tokens
    usage_incomplete: bool | None
    attempts: list[Session]
    stops: list[StopReport]
    persistence_errors: list[str]
    policy_findings: list[str]
    problems: list[str]
    activity_capped: bool
    harness_version: str
    harness_update: Mapping[str, bool | str | None] | None
    raw_rc: int | None
    stop: str | None
    timed_out: bool
    attempt_problems: list[Record]
    git_before: Mapping[str, object]
    git_after: Mapping[str, object]
    git_violation: bool
    turns: object
    stop_report: Stopped
    reason: str | None
    write: bool
    sandbox: str
    fallback: list[list[str]]


class StoppedProcess(TypedDict):
    kind: str
    identity: ProcessIdentity
    observation: str
    survivors: list[int]


class Stopped(TypedDict):
    processes: list[StoppedProcess]
    survivors: list[int]
    uncertain: bool
