"""Machine-wide records with parent filters; only a result establishes completion."""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Unpack, cast

from any_agent import Summary, Usage, sum_usage
from app_dirs import data_dir
from atomic_io import atomic_write_json, atomic_write_text
from process_lock import ProcessLock
from stream_proc import OwnedProcess, inspect_process, observe_owned

from . import harnesses, hosts
from .jsonl import complete_records
from .records import ProcessIdentity, Record, Session, Tokens, verification_record

State = Literal["launching", "running", "done", "failed", "stopped", "interrupted", "unknown"]
TERMINAL = ("done", "failed", "stopped", "interrupted")  # nothing more will happen; `unknown` is neither terminal nor active
ANSWER = 4000
Activities = list[Record]
Records = list[Session]  # `Registry.list` shadows the builtin inside the class body
_MUTEX = threading.RLock()
COMPONENT = re.compile(r"[A-Za-z0-9_-]{1,160}")


def owner_label(row: Session) -> str:
    """The owning session as a person reads it: the name the caller gave, else host, folder and short id."""
    return row.get("owner") or f"{row.get('host') or 'Unknown'} · {Path(row.get('cwd') or '.').name} · {str(row['parent_id'])[:6]}"


def usage(result: Session) -> Usage | None:
    """Read persisted invocation counts; cumulative thread totals are never session usage."""
    return Summary(
        res={"tokens": result["tokens"], "usage_incomplete": result.get("usage_incomplete")}
        if "tokens" in result
        else result.get("summary", {}).get("res", {})
    ).usage()


def token_counts(used: Usage) -> Tokens:
    counts = {"in": used.input, "cached": used.cached, "out": used.output}
    return counts | {"reasoning": used.reasoning} if used.reasoning is not None else counts  # reasoning is part of out; absent = unreported


def total_usage(result: Session) -> Usage:
    return sum_usage(usage(attempt) for attempt in result.get("attempts") or [result])


def attempt_rows(result: Session) -> Records:
    return [
        {
            "harness": a.get("harness", ""),
            "sandbox": a.get("sandbox", ""),
            "model": a.get("actual_model") or a.get("model") or "default",
            "state": a.get("state", ""),
            "reason": (a.get("outcome") or {}).get("reason"),
            "tokens": token_counts(usage(a) or Usage()),
            "usage_incomplete": (usage(a) or Usage()).incomplete,
        }
        for a in result.get("attempts", [])
    ]


def component(value: str) -> str:
    if not COMPONENT.fullmatch(value):
        raise ValueError("invalid registry id")
    return value


@dataclass(frozen=True)
class Request:
    harness: str
    model: str
    effort: str
    cwd: str
    brief: str
    exe: str = ""
    timeout: float = 0
    activity_cap: int = 1 << 20
    write: bool = False
    sandbox: str = ""
    resume: str | None = None
    title: str = ""
    owner: str = ""
    role: str = ""
    requested: str = ""  # the model name the caller asked for, as typed
    fallback: tuple[tuple[str, str], ...] = ()
    harness_root: str = ""
    previous_session: str = ""
    assignment: str = ""  # first session's id; resumes inherit

    def __post_init__(self) -> None:
        if self.harness:
            sandbox, _label = harnesses.ADAPTERS[self.harness].access(self.write and self.role not in ("scout", "think"), self.sandbox)
            object.__setattr__(self, "sandbox", sandbox)


def identity(pid: int) -> ProcessIdentity:
    observed = inspect_process(pid)
    if observed.kind != "matching" or observed.identity is None:
        raise RuntimeError("process identity unavailable")
    return asdict(observed.identity)


def observation(raw: ProcessIdentity | None) -> str:
    if not raw:
        return "unknown"
    return observe_owned(OwnedProcess(raw["pid"], raw["pgid"], raw["start"], raw["boot"])).kind


@lru_cache(maxsize=1024)
def delivery_state(path: Path, signature: tuple[int, int]) -> bool:
    return bool(json.loads(path.read_text()).get("delivered", True))


class Registry:
    def __init__(self, parent: str | None = None) -> None:
        self.root = Path(os.environ.get("DELEGATE_DATA_DIR") or data_dir("delegate")).resolve()
        host = hosts.detect(os.environ)
        self.host = host.kind if host else "Unknown"
        self.parent = component(parent if parent is not None else host.parent_id if host else "unscoped")
        self.base = self.root / "sessions" / self.parent
        self.corrupt: dict[str, str] = {}

    def safe(self, path: Path) -> Path:
        path = path.absolute()
        if not path.resolve().is_relative_to(self.root):
            raise ValueError("path outside data directory")
        return path

    def path(self, session: str) -> Path:
        return self.safe(self.base / component(session))

    def file(self, directory: Path, name: str) -> Path:
        if directory.parent != self.base or directory != self.path(directory.name):
            raise ValueError("session outside parent scope")
        return self.safe(directory / name)

    def read(self, directory: Path, name: str) -> Session:
        return cast(Session, json.loads(self.file(directory, name).read_text()))

    def request(self, directory: Path) -> Request:
        return Request(**json.loads(self.file(directory, "request.json").read_text()))

    def put(self, directory: Path, name: str, value: Mapping[str, object]) -> None:
        atomic_write_json(self.file(directory, name), value)

    def lock(self, directory: Path) -> ProcessLock:
        return ProcessLock.acquire_exclusive(self.file(directory, "state.lock"), timeout=5)

    def create(self, request: Request) -> Path:
        if not harnesses.ADAPTERS.get(request.harness):
            raise ValueError("unknown harness")
        if request.timeout < 0 or request.activity_cap < 0:
            raise ValueError("negative limit")
        directory = self.path(uuid.uuid4().hex)
        directory.mkdir(parents=True, mode=0o700)
        brief = self.file(directory, "brief.txt")
        text = Path(request.brief).read_text()
        atomic_write_text(brief, text)
        raw = asdict(request) | {"cwd": str(Path(request.cwd).resolve()), "brief": str(brief)}
        raw["assignment"] = request.assignment or directory.name
        self.put(directory, "request.json", raw)
        self.put(
            directory,
            "state.json",
            {
                "brief_preview": text.splitlines()[0] if text else "",
                "session_id": directory.name,
                "attempt_id": uuid.uuid4().hex,
                "parent_id": self.parent,
                "host_session_id": (host.host_session_id if (host := hosts.detect(os.environ)) else None),
                "host": self.host,
                "state": "launching",
                "delivered": False,
                "sandbox": harnesses.ADAPTERS[request.harness].access(request.write, request.sandbox)[1],
                "created_at": time.time(),
                "started_at": None,
                "ended_at": None,
                "updated_at": time.time(),
                "requested_model": request.model,
                "requested_effort": request.effort,
                "actual_model": "",
                "actual_effort": "",
                "vendor_ref": request.resume,
                "launcher": identity(os.getpid()),
            },
        )
        return directory

    def update(self, directory: Path, **fields: Unpack[Session]) -> Session:
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            state.update(fields)
            state["updated_at"] = time.time()
            self.put(directory, "state.json", state)
            return state

    def status(self, session: str) -> Session:
        directory = self.path(session)
        result_path = self.file(directory, "result.json")
        try:
            result = self.read(directory, "result.json")
        except FileNotFoundError:
            result = None
        if result is None:
            with _MUTEX, self.lock(directory):
                state = self.read(directory, "state.json")
                result = self.read(directory, "result.json") if result_path.exists() else {}
                if not result:
                    self.reconcile(directory, state)
        else:
            state = self.read(directory, "state.json")
        if result:
            state["state"] = result["state"]
        request = self.read(directory, "request.json")
        return (
            request
            | state
            | {
                "session_dir": str(directory),
                "delivered": bool(state.get("delivered", True)),
                "transcript": result.get("transcript", {"path": None, "unavailable": "no result recorded"}),
                "problems": result.get("problems", []),
                "verification": verification_record(result.get("verification")),
                "answer_preview": (result.get("summary", {}).get("text") or "")[:300],
                "outcome": result.get("outcome"),
                "harness_version": result.get("harness_version", ""),
                "harness_update": result.get("harness_update"),
                "full_answer": str(result_path) if len(result.get("summary", {}).get("text") or "") > ANSWER else None,
                "tokens": result.get("tokens") or token_counts(total_usage(result)),
                "usage_incomplete": result.get("usage_incomplete"),
                "attempts": attempt_rows(result),
                "turns": result.get("summary", {}).get("res", {}).get("turns"),
            }
        )

    def acknowledge(self, directory: Path) -> None:
        """A terminal parent read is durable; result.json remains immutable and replayable."""
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            if not state.get("delivered"):
                state["delivered"] = True
                self.put(directory, "state.json", state)

    def reconcile(self, directory: Path, state: Session) -> None:
        """Called under the state lock. Absence differs from an unreadable identity."""
        if state["state"] == "interrupted":
            return
        before = state.copy()
        identities = [state.get("supervisor") or state.get("launcher")]
        if state.get("verifier") or state.get("worker"):
            identities.append(state.get("verifier") or state["worker"])
        seen = [observation(raw) for raw in identities]
        now = time.time()
        dead = any(kind in ("gone", "different_process") for kind in seen)
        grace = 2 if seen[0] == "gone" else 60
        if seen[0] == "different_process" or (dead and now - state.setdefault("dead_since", now) >= grace):
            state.update(state="interrupted", interrupted_at=now)
        elif "unknown" in seen or state["state"] in ("done", "failed", "stopped"):
            state["state"] = "unknown"
        if not dead:
            state.pop("dead_since", None)
        if state != before:
            state["updated_at"] = now
            self.put(directory, "state.json", state)

    def verification_phase(self, directory: Path) -> str:
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            if state.get("stop_requested"):
                return "verification cancelled"
            if state.get("worker") and observation(state["worker"]) not in ("gone", "different_process"):
                return "worker custody uncertain"
            state.update(worker=None, phase="verifying", state="running", updated_at=time.time())
            state.pop("dead_since", None)
            self.put(directory, "state.json", state)
            return ""

    def directories(self, root: Path) -> list[Path]:
        root = self.safe(root)
        if not root.exists():
            return []
        return [self.safe(p) for p in sorted(root.iterdir()) if COMPONENT.fullmatch(p.name) and p.is_dir()]

    def parents(self) -> list[str]:
        return [p.name for p in self.directories(self.root / "sessions")]

    def list(self, parent: str | None = None) -> list[Session]:
        scoped = self if parent is None or parent == self.parent else Registry(parent)
        return self.scan((scoped, p) for p in scoped.directories(scoped.base))

    def scan(self, directories: Iterable[tuple[Registry, Path]]) -> Records:
        rows = []
        for scoped, p in directories:
            if scoped.file(p, "state.json").is_file():
                try:
                    rows.append(scoped.status(p.name))
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    self.corrupt[p.name] = f"{type(exc).__name__}: {exc}"[:80]
        return rows

    def list_all(self) -> Records:
        self.corrupt = {}
        return [record for parent in self.parents() for record in self.list(parent=parent)]

    def recent(self, count: int = 10) -> tuple[Records, int]:
        """Read unfinished and undelivered records plus the newest published results."""
        self.corrupt = {}
        pending = []
        finished = []
        for parent in self.parents():
            scoped = Registry(parent)
            for directory in scoped.directories(scoped.base):
                try:
                    modified = scoped.file(directory, "result.json").stat().st_mtime_ns
                except FileNotFoundError:
                    pending.append((scoped, directory))
                else:
                    finished.append((modified, scoped, directory))
        finished.sort(key=lambda item: item[0], reverse=True)
        selected = [(scoped, path) for _, scoped, path in finished[:count]]
        for _, scoped, path in finished[count:]:
            try:
                state_path = scoped.file(path, "state.json")
                stat = state_path.stat()
                if not delivery_state(state_path, (stat.st_mtime_ns, stat.st_size)):
                    selected.append((scoped, path))
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                self.corrupt[path.name] = f"{type(exc).__name__}: {exc}"[:80]
        return self.scan(pending + selected), len(finished) - len(selected)

    def locate(self, session: str) -> tuple[Registry, Path]:
        """Resolve a machine-wide id; refuse ambiguous ids rather than stopping either."""
        component(session)
        matches = []
        for parent in self.parents():
            scoped = Registry(parent)
            directories = [scoped.path(session)] if re.fullmatch(r"[0-9a-f]{32}", session) else scoped.directories(scoped.base)
            for directory in directories:
                if (directory.name == session or (len(session) >= 8 and directory.name.startswith(session))) and scoped.file(
                    directory, "state.json"
                ).is_file():
                    matches.append((scoped, directory))
        matches = [match for match in matches if match[1].name == session] or matches
        if not matches:
            raise FileNotFoundError("session not found: " + session)
        if len(matches) != 1:
            raise ValueError("ambiguous session id: " + session + "; matches: " + ", ".join(p.name for _, p in matches))
        if matches[0][1].name in self.corrupt:
            raise ValueError(f"corrupt: {matches[0][1].name}: {self.corrupt[matches[0][1].name]}")
        return matches[0]

    def activity(self, session: str) -> Activities:
        path = self.file(self.path(session), "activity.jsonl")
        records, _ = complete_records(path)
        return [item for _, item in records]

    def finish(self, directory: Path, result: Session) -> None:
        used = total_usage(result)
        result = result | {"tokens": token_counts(used), "usage_incomplete": used.incomplete}
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            if state.get("stop_requested") and (receipt := result.get("verification")):
                result["verification"] = receipt | {"disposition": "unverified", "reason": "verification cancelled"}
            state.update(
                state=result["state"],
                phase="",
                reason=None,
                ended_at=time.time(),
                updated_at=time.time(),
                actual_model=result.get("actual_model", ""),
                actual_effort=result.get("actual_effort", ""),
                vendor_ref=result.get("vendor_ref") or state["vendor_ref"],
            )
            try:
                self.publish_file(directory, "state.json", state)
                self.publish_file(directory, "result.json", result)  # commit marker, always last
            except (OSError, ValueError) as exc:
                state.update(state="unknown", persistence_errors=[f"publish: {exc}"])
                self.put(directory, "state.json", state)
                raise

    def publish_file(self, directory: Path, name: str, value: Mapping[str, object]) -> None:
        """Read back uncertain publication before retrying once, including rename-then-error."""
        for attempt in range(2):
            try:
                self.put(directory, name, value)
                return
            except (OSError, ValueError):
                try:
                    if self.read(directory, name) == value:
                        return
                except (OSError, ValueError):
                    pass
                if attempt:
                    raise
