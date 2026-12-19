"""Shared persisted and wire records; unknown event payloads remain object-valued maps."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NotRequired, TypedDict, Unpack, cast

from any_agent.command import CommandReason

type Json = Mapping[str, Json] | Sequence[Json] | str | int | float | bool | None

Record = dict[str, object]
Tokens = dict[str, int | None]


class Outcome(TypedDict, total=False):
    reason: str
    detail: str
    source: str
    exhaustion: str
    evidence: Record


class Transcript(TypedDict, total=False):
    path: str | None
    unavailable: str | None


class SavedSummary(TypedDict, total=False):
    rc: int | None
    text: str
    res: dict[str, Json]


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


class Candidate(TypedDict):
    tree: str
    object_format: str
    captured_at: float
    changes: list[Record]
    bytes: int
    elapsed_ms: int


class Verification(TypedDict, total=False):
    v: int
    assignment: Record
    contract: Record | None
    base: Record | None
    candidate: Candidate | None
    gate: Record | None
    checks: list[Record]
    probes: None
    review: None
    disposition: str
    reason: str
    protected_paths: list[str]
    isolation: str
    verifier: str
    after_tree: str


def passed(raw: Record) -> bool:
    """Acceptance evidence: a complete passing gate run under gate approval, over one unchanged candidate tree."""
    checks, captured = cast(list[Record], raw["checks"]), cast(Record, raw["candidate"])
    return (
        bool(checks)
        and all(c.get("outcome") == "passed" and c.get("rc") == 0 and not c.get("signal") and c.get("log_complete") is True for c in checks)
        and cast(Record, raw["contract"]).get("approval") == "gate"
        and raw.get("after_tree") == captured["tree"]
    )


def verification_record(raw: object) -> Verification | None:
    if not isinstance(raw, dict) or type(raw.get("v")) is not int or raw["v"] != 1:
        return None
    if not {"assignment", "contract", "base", "candidate", "gate", "checks", "probes", "review", "disposition", "reason"} <= raw.keys():
        return None
    captured = raw["candidate"]
    invalid = any(raw[k] is not None and not isinstance(raw[k], dict) for k in ("assignment", "contract", "base", "candidate", "gate"))
    if (
        raw["disposition"] not in ("accepted", "rejected", "unverified", "superseded")
        or not isinstance(raw["reason"], str)
        or invalid
        or (captured is not None and (not isinstance(captured.get("tree"), str) or not isinstance(captured.get("changes"), list)))
        or not isinstance(raw["checks"], list)
        or (raw["disposition"] in ("accepted", "rejected") and not all(raw[k] for k in ("base", "candidate", "contract", "gate")))
    ):
        return None
    if raw["disposition"] == "accepted" and not (all(isinstance(c, dict) for c in raw["checks"]) and passed(raw)):
        return cast(Verification, raw | {"disposition": "unverified", "reason": "invalid acceptance evidence", "candidate": None})
    return cast(Verification, raw)


class SessionIdentity(TypedDict, total=False):
    """Registry-owned context fixed when the session is created."""

    session_id: str
    parent_id: str
    host: str
    host_session_id: str | None
    cwd: str
    brief: str
    route: str
    assignment: str
    title: str
    owner: str
    role: str
    session_dir: str


class SessionLaunch(TypedDict, total=False):
    """Registry-owned launch selection, replaced when fallback advances."""

    harness: str
    model: str
    effort: str
    requested: str
    lane_name: str
    lane_kind: str
    write: bool
    sandbox: str
    fallback: list[list[str]]


class SessionLiveness(TypedDict, total=False):
    """Registry lifecycle and process custody, persisted under the state lock."""

    attempt_id: str
    state: str
    delivered: bool
    created_at: float
    started_at: float | None
    ended_at: float | None
    admitted_at: float
    reserved_usd: float
    updated_at: float
    dead_since: float
    launcher: ProcessIdentity | None
    supervisor: ProcessIdentity | None
    worker: ProcessIdentity | None
    verifier: ProcessIdentity | None
    verifier_survivors: list[int]
    stop_requested: bool
    launch_error: str
    resumed_by: str
    stop_report: Stopped
    reason: str | None
    phase: str


class SessionResult(TypedDict, total=False):
    """Worker-owned execution evidence, projected from attempts before publication."""

    actual_model: str
    actual_effort: str
    vendor_ref: str | None
    answer_preview: str
    full_answer: str | None
    transcript: Transcript
    outcome: Outcome | None
    summary: SavedSummary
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
    verification: Verification | None


class SessionUsage(TypedDict, total=False):
    """Invocation counters interpreted and aggregated by usage.py."""

    tokens: Tokens
    accounting: Record


class Session(TypedDict, total=False):
    identity: SessionIdentity
    launch: SessionLaunch
    liveness: SessionLiveness
    result: SessionResult
    usage: SessionUsage


class LegacyRecord(ValueError):
    """An obsolete stored schema, excluded from discovery without migration."""


def stored_session(raw: object) -> Session:
    if isinstance(raw, dict) and (
        ({"state", "session_id"} & raw.keys() and raw.keys().isdisjoint(("identity", "launch", "liveness")))
        or any(
            isinstance(raw.get(part), dict) and fields & raw[part].keys()
            for part, fields in (("identity", {"license_set"}), ("launch", {"license_name", "license_kind"}))
        )
    ):
        raise LegacyRecord("legacy session format")
    if (
        not isinstance(raw, dict)
        or set(raw) != {"identity", "launch", "liveness", "result", "usage"}
        or not all(isinstance(part, dict) for part in raw.values())
        or any(raw[key].keys() - cls.__annotations__.keys() for key, cls in (("identity", SessionIdentity), ("launch", SessionLaunch)))
    ):
        raise ValueError("unsupported session format: expected nested parts")
    return cast(Session, raw)


def wire_session(row: Session) -> Record:
    """Project nested storage onto the public CLI/console session shape."""
    flat: Record = {**row["identity"], **row["launch"], **row["liveness"], **row["result"], **row["usage"]}
    flat.update(row["usage"].get("accounting", {}))
    flat.pop("accounting", None)
    if "attempts" in row["result"]:
        flat["attempts"] = [wire_session(attempt) for attempt in row["result"]["attempts"]]
    return flat


def updated(row: Session, **parts: Unpack[Session]) -> Session:
    """Copy a session, merging only the supplied fields within each part."""
    return Session(
        identity=row["identity"] | parts.get("identity", {}),
        launch=row["launch"] | parts.get("launch", {}),
        liveness=row["liveness"] | parts.get("liveness", {}),
        result=row["result"] | parts.get("result", {}),
        usage=row["usage"] | parts.get("usage", {}),
    )


class StoppedProcess(TypedDict):
    kind: str
    identity: ProcessIdentity
    observation: str
    survivors: list[int]


class Stopped(TypedDict):
    processes: list[StoppedProcess]
    survivors: list[int]
    uncertain: bool


class Window(TypedDict):
    window_minutes: float
    label: str
    used: float
    resets_at: float | None


class Reading(TypedDict):
    at: float
    reached: str | None
    windows: list[Window]


type FileStamp = tuple[int, int] | tuple[str, tuple[int, int] | None]


class Snapshot(TypedDict, total=False):
    head: str | None
    branch: str | None
    unavailable: str | None
    files: dict[str, FileStamp]
    files_capped: bool
    files_unavailable: str | None


class SavedWeb(TypedDict, total=False):
    port: int
    version: list[int]
    identity: ProcessIdentity
    moved_from: int
    move_reason: str


class Content(TypedDict):
    type: str
    text: str


class FileInfo(TypedDict):
    session: str
    parent_id: str
    transcript: Transcript
    activity: str


Meta = TypedDict("Meta", {"delegate/files": list[FileInfo], "delegate/url": str, "delegate/parent": str})


class ToolResult(TypedDict):
    content: list[Content]
    isError: bool
    _meta: Meta


class ToolSchema(TypedDict):
    type: str
    properties: dict[str, dict[str, str | int | list[str]]]
    required: NotRequired[list[str]]
    additionalProperties: bool


class Tool(TypedDict):
    name: str
    description: str
    inputSchema: ToolSchema


class RPCError(TypedDict):
    code: int
    message: str


class Reply(TypedDict, total=False):
    content: list[Content]
    isError: bool
    _meta: Meta | Record
    resultType: str
    supportedVersions: list[str]
    taskId: str
    assignmentId: str
    status: str
    statusMessage: str
    createdAt: str
    lastUpdatedAt: str
    ttlMs: int | None
    cacheScope: str
    pollIntervalMs: int
    result: Reply
    error: RPCError
    tools: list[Tool]
    protocolVersion: object
    capabilities: Record
    serverInfo: dict[str, str]


class CurrentActivity(TypedDict):
    kind: str
    name: str
    text: str
    at: float


class ActivitySummary(TypedDict, total=False):
    current: CurrentActivity
    output_tail: list[str]
    commands: dict[str, int]
    last_activity_at: float | None
    problems: list[str]
    reasons: set[CommandReason | None]


Counts = TypedDict(
    "Counts",
    {"in": int | None, "cached": int | None, "out": int | None, "reasoning": int | None, "usage_incomplete": bool | None},
)


class SpendGroup(TypedDict):
    parent_id: str
    day: str
    role: str
    model: str
    harness: str
    owner_label: str
    sessions: int
    usages: list[Counts]
    unknown_sessions: set[int]


class SpendRow(Counts):
    parent_id: str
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
    speed: list[Record]
    now: float
    days: int
    calendar_days: list[str]
    period_start: float
    rows: list[SpendRow]
    totals: Totals


class ConsoleRow(TypedDict, total=False):
    stuck: bool
    answered: bool
    delivered: bool
    launcher_name: str | None
    verification: Verification | None
    verification_text: str
    owner: str | None
    host_session_id: str | None
    sandbox: str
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
    attempts: list[Record]


class Overview(TypedDict):
    now: float
    root: str
    quota: dict[str, Reading] | None
    rows: list[ConsoleRow]
    corrupt: dict[str, str]
    history_truncated: bool
    history_omitted: int
    issues: list[Record]


class HistoryPage(TypedDict):
    issues: list[Record]
    rows: list[ConsoleRow]
    next: int
    remaining: int
