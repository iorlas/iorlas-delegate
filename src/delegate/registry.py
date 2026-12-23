"""Machine-wide records with parent filters; only a result establishes completion."""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from collections.abc import Iterable, Mapping
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Unpack, cast

from any_agent import Usage
from app_dirs import data_dir
from atomic_io import atomic_write_json, atomic_write_text
from process_lock import ProcessLock
from stream_proc import OwnedProcess, inspect_process, observe_owned

from . import harnesses, hosts, lanes, records
from .jsonl import complete_records
from .records import ProcessIdentity, Record, Session, SessionIdentity, SessionLaunch, updated, verification_record
from .usage import token_counts, total_cost, total_usage, usage

TERMINAL = ("done", "failed", "stopped", "interrupted")  # nothing more will happen; `unknown` is neither terminal nor active
BRIEF_REFERENCE = "Original brief: "
ANSWER = 4000
Activities = list[Record]
Records = list[Session]  # `Registry.list` shadows the builtin inside the class body
_MUTEX = threading.RLock()
COMPONENT = re.compile(r"[A-Za-z0-9_-]{1,160}")


def owner_label(row: Session) -> str:
    """The owning session as a person reads it: the name the caller gave, else host, folder and short id."""
    info = row["identity"]
    return info.get("owner") or f"{info.get('host') or 'Unknown'} · {Path(info.get('cwd') or '.').name} · {info['parent_id'][:6]}"


def attempt_rows(result: Session) -> Records:
    return [
        Session(
            identity={},
            launch={
                "harness": a["launch"].get("harness", ""),
                "sandbox": a["launch"].get("sandbox", ""),
                "model": a["result"].get("actual_model") or a["launch"].get("model") or "default",
            },
            liveness={"state": a["liveness"].get("state", ""), "reason": (a["result"].get("outcome") or {}).get("reason")},
            result={},
            usage={"tokens": token_counts(usage(a) or Usage()), "accounting": a["usage"].get("accounting", {})},
        )
        for a in result["result"].get("attempts", [])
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
    route: str = ""
    lane_name: str = ""
    lane_kind: str = ""
    api_key_env: str = ""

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
    raw = records.stored_session(json.loads(path.read_text()))
    return bool(raw["liveness"].get("delivered", True))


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
        if directory.parent != self.base:
            raise ValueError("session outside parent scope")
        component(directory.name)
        return self.safe(directory / name)

    def read(self, directory: Path, name: str) -> Session:
        return records.stored_session(json.loads(self.file(directory, name).read_text()))

    def request(self, directory: Path) -> Request:
        return Request(**json.loads(self.file(directory, "request.json").read_text()))

    def put(self, directory: Path, name: str, value: Mapping[str, object]) -> None:
        atomic_write_json(self.file(directory, name), lanes.safe(value))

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
        raw["title"] = request.title or (text.splitlines()[0][:60] if text else "")
        raw["assignment"] = request.assignment or directory.name
        self.put(directory, "request.json", raw)
        state = Session(
            identity=cast(SessionIdentity, {k: raw[k] for k in SessionIdentity.__annotations__ if k in raw})
            | {
                "session_id": directory.name,
                "parent_id": self.parent,
                "host": self.host,
                "host_session_id": (host.host_session_id if (host := hosts.detect(os.environ)) else None),
            },
            launch=cast(SessionLaunch, {k: raw[k] for k in SessionLaunch.__annotations__ if k in raw})
            | {
                "sandbox": harnesses.ADAPTERS[request.harness].access(request.write, request.sandbox)[1],
            },
            liveness={
                "attempt_id": uuid.uuid4().hex,
                "state": "launching",
                "delivered": False,
                "created_at": time.time(),
                "started_at": None,
                "ended_at": None,
                "updated_at": time.time(),
                "launcher": identity(os.getpid()),
            },
            result={"actual_model": "", "actual_effort": "", "vendor_ref": request.resume},
            usage={},
        )
        self.put(directory, "state.json", state)
        return directory

    def update(self, directory: Path, **fields: Unpack[Session]) -> Session:
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            state = updated(state, **fields)
            state["liveness"]["updated_at"] = time.time()
            self.put(directory, "state.json", state)
            return state

    def register_worker(self, directory: Path, process: ProcessIdentity, ref: str | None) -> None:
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            if state["liveness"].get("stop_requested"):
                raise RuntimeError("stop requested before registration")
            state["liveness"].update(worker=process, state="running", updated_at=time.time())
            state["result"]["vendor_ref"] = ref or state["result"]["vendor_ref"]
            self.put(directory, "state.json", state)

    def advance(self, directory: Path, request: Request, current: Session) -> Session:
        state = updated(
            current,
            liveness={"attempt_id": uuid.uuid4().hex, "worker": None, "state": "launching"},
            result={"vendor_ref": None},
            launch=cast(SessionLaunch, {key: value for key, value in asdict(request).items() if key in SessionLaunch.__annotations__})
            | {
                "sandbox": harnesses.ADAPTERS[request.harness].access(request.write, request.sandbox)[1],
                "fallback": [list(pair) for pair in request.fallback],
            },
        )
        state["liveness"].pop("admitted_at", None)
        state["liveness"].pop("reserved_usd", None)
        self.put(directory, "request.json", asdict(request))
        self.put(directory, "state.json", state)
        return state

    def status(self, session: str, *, observe: bool = False) -> Session:
        # read() validates each file immediately before opening; avoid resolving the same paths twice.
        directory = self.base / component(session)
        result_path = directory / "result.json"
        try:
            result = self.read(directory, "result.json")
        except FileNotFoundError:
            result = None
        if result is None:
            with nullcontext() if observe else _MUTEX, nullcontext() if observe else self.lock(directory):
                state = self.read(directory, "state.json")
                result = self.read(directory, "result.json") if result_path.exists() else None
                if result is None:
                    self.reconcile(directory, state, persist=not observe)
        else:
            state = self.read(directory, "state.json")
        if result:
            state["liveness"]["state"] = result["liveness"]["state"]
        result = result or Session(identity={}, launch={}, liveness={}, result={}, usage={})
        state["liveness"]["delivered"] = bool(state["liveness"].get("delivered", True))
        return Session(
            identity=state["identity"] | {"session_dir": str(directory)},
            launch=state["launch"],
            liveness=state["liveness"],
            result=state["result"]
            | {
                "transcript": result["result"].get("transcript", {"path": None, "unavailable": "no result recorded"}),
                "problems": result["result"].get("problems", []),
                "verification": verification_record(result["result"].get("verification")),
                "answer_preview": (result["result"].get("summary", {}).get("text") or "")[:300],
                "outcome": result["result"].get("outcome"),
                "harness_version": result["result"].get("harness_version", ""),
                "harness_update": result["result"].get("harness_update"),
                "full_answer": str(result_path) if len(result["result"].get("summary", {}).get("text") or "") > ANSWER else None,
                "attempts": attempt_rows(result),
                "turns": result["result"].get("summary", {}).get("res", {}).get("turns"),
            },
            usage={
                "tokens": result["usage"].get("tokens") or token_counts(total_usage(result)),
                "accounting": result["usage"].get("accounting", {}),
            },
        )

    def acknowledge(self, directory: Path) -> None:
        """A terminal parent read is durable; result.json remains immutable and replayable."""
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            if not state["liveness"].get("delivered"):
                state["liveness"]["delivered"] = True
                self.put(directory, "state.json", state)

    def reconcile(self, directory: Path, state: Session, *, persist: bool = True) -> None:
        """Project custody; persistence requires the state lock."""
        if state["liveness"]["state"] == "interrupted":
            return
        before, now = state["liveness"].copy(), time.time()
        identities = [state["liveness"].get("supervisor") or state["liveness"].get("launcher")]
        if state["liveness"].get("verifier") or state["liveness"].get("worker"):
            identities.append(state["liveness"].get("verifier") or state["liveness"]["worker"])
        seen = [observation(raw) for raw in identities]
        dead = any(kind in ("gone", "different_process") for kind in seen)
        grace = 2 if seen[0] == "gone" else 60
        if seen[0] == "different_process" or (dead and now - state["liveness"].setdefault("dead_since", now) >= grace):
            state["liveness"].update(state="interrupted")
        elif "unknown" in seen or (dead and not persist) or state["liveness"]["state"] in TERMINAL:
            state["liveness"]["state"] = "unknown"
        if not dead:
            state["liveness"].pop("dead_since", None)
        if state["liveness"] != before:
            state["liveness"]["updated_at"] = now
            if persist:
                self.put(directory, "state.json", state)

    def verification_phase(self, directory: Path) -> str:
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            if state["liveness"].get("stop_requested"):
                return "verification cancelled"
            if state["liveness"].get("worker") and observation(state["liveness"]["worker"]) not in ("gone", "different_process"):
                return "worker custody uncertain"
            state["liveness"].update(worker=None, phase="verifying", state="running", updated_at=time.time())
            state["liveness"].pop("dead_since", None)
            self.put(directory, "state.json", state)
            return ""

    def directories(self, root: Path) -> list[Path]:
        root = self.safe(root)
        if not root.exists():
            return []
        return [self.safe(p) for p in sorted(root.iterdir()) if COMPONENT.fullmatch(p.name) and p.is_dir()]

    def parents(self) -> list[str]:
        return [p.name for p in self.directories(self.root / "sessions")]

    def list(self, parent: str | None = None, *, observe: bool = False) -> list[Session]:
        scoped = self if parent is None or parent == self.parent else Registry(parent)
        return self.scan(((scoped, p) for p in scoped.directories(scoped.base)), observe=observe)

    def scan(self, directories: Iterable[tuple[Registry, Path]], *, observe: bool = False) -> Records:
        rows = []
        for scoped, p in directories:
            if p.parent != scoped.base:
                raise ValueError("session outside parent scope")
            # This is only an existence probe; status/read validate every path before opening it.
            if (p / "state.json").is_file():
                try:
                    rows.append(scoped.status(p.name, observe=observe))
                except records.LegacyRecord:
                    continue
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    self.corrupt[p.name] = f"{type(exc).__name__}: {exc}"[:80]
        return rows

    def list_all(self, *, observe: bool = False) -> Records:
        self.corrupt = {}
        return [record for parent in self.parents() for record in self.list(parent=parent, observe=observe)]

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
            except records.LegacyRecord:
                continue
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
        used, amount = total_usage(result), total_cost(result)
        accounting = result["usage"].get("accounting", {}) | {"usage_incomplete": used.incomplete}
        accounting.update(cost_usd=amount, cost_source="harness" if amount is not None else "unknown")
        result = updated(result, usage={"tokens": token_counts(used), "accounting": accounting})
        with _MUTEX, self.lock(directory):
            state = self.read(directory, "state.json")
            if "reserved_usd" in result["liveness"]:
                state["liveness"]["reserved_usd"] = result["liveness"]["reserved_usd"]
            if state["liveness"].get("stop_requested") and (receipt := result["result"].get("verification")):
                result["result"]["verification"] = receipt | {"disposition": "unverified", "reason": "verification cancelled"}
            state["liveness"].update(
                state=result["liveness"]["state"],
                phase="",
                reason=None,
                ended_at=time.time(),
                updated_at=time.time(),
            )
            state["result"].update(
                actual_model=result["result"].get("actual_model", ""),
                actual_effort=result["result"].get("actual_effort", ""),
                vendor_ref=result["result"].get("vendor_ref") or state["result"]["vendor_ref"],
            )
            try:
                self.publish_file(directory, "state.json", state)
                self.publish_file(directory, "result.json", result)  # commit marker, always last
            except (OSError, ValueError) as exc:
                state["liveness"]["state"] = "unknown"
                state["result"]["persistence_errors"] = [f"publish: {exc}"]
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
