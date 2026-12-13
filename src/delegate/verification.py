"""Supervisor-owned receipts. Missing prerequisites never prevent delegation or imply a green gate."""

import hashlib
import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import cast

from app_dirs import config_dir
from stream_proc import OwnedProcess, Result, observe_tree, run_registered, stop_pid, table

from . import candidate
from .environment import worker_env
from .records import Record, Session, Stopped, StoppedProcess, Verification
from .registry import _MUTEX, Registry, Request

DECLARATION = ".config/delegate/verify.json"
PROTECTED = {"tests", "test", "fixtures", ".config", ".github", ".gitlab", "scripts", "bin", "tools"}
RECIPES = {"justfile", "makefile", "pyproject.toml", "package.json", "cargo.toml", ".gitattributes", ".gitignore"}


def reason(receipt: Verification, detail: str, disposition: str = "unverified") -> Verification:
    return Verification(receipt, disposition=disposition, reason=detail[:240])


def declaration(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or type(value.get("v")) is not int or value["v"] != 1:
        raise ValueError("invalid declaration version")
    if set(value) - {"v", "gate", "editable", "timeout_s", "acceptance"}:
        raise ValueError("invalid declaration fields")
    argv, editable = value.get("gate"), value.get("editable")
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a and "\0" not in a for a in argv):
        raise ValueError("invalid gate argv")
    if (
        not isinstance(editable, list)
        or not editable
        or not all(
            isinstance(p, str) and p and not p.startswith("/") and not set(p.rstrip("/").split("/")) & {"", ".", ".."} for p in editable
        )
    ):
        raise ValueError("invalid editable scope")
    timeout = value.get("timeout_s", 900)
    if type(timeout) is not int or not 0 < timeout <= 3600 or value.get("acceptance", "review") not in ("review", "gate"):
        raise ValueError("invalid gate policy")
    return cast(dict[str, object], value)


def approval(receipt: Verification) -> str | None:
    value, contract = receipt["base"], receipt["contract"]
    if not value or not contract:
        return None
    approvals = json.loads((config_dir("delegate") / "verification.json").read_text())
    mode = approvals.get(candidate.identity(value), {}).get(contract["digest"]) if isinstance(approvals, dict) else None
    return mode if mode in ("gate", "review") else None


def approved(receipt: Verification) -> bool:
    mode = approval(receipt)
    return mode is not None and mode == (receipt["contract"] or {}).get("approval")


def contract(receipt: Verification) -> Verification:
    value = receipt["base"]
    if not value:
        raise ValueError("no Git repository")
    root = Path(str(value["root"]))
    listing = candidate.git(root, "ls-tree", str(value["commit"]), "--", DECLARATION)
    if not listing:
        raise ValueError("no declaration")
    oid = listing.split()[2].decode()
    raw = candidate.git(root, "cat-file", "blob", oid)
    if len(raw) > 16000:
        raise ValueError("declaration bound exceeded")
    declared = declaration(json.loads(raw))
    receipt["contract"] = {
        "source": f"{value['commit']}:{DECLARATION}",
        "digest": hashlib.sha256(raw).hexdigest(),
        "scope": declared["editable"],
        "required": True,
        "acceptance": declared.get("acceptance", "review"),
    }
    receipt["gate"] = {
        "name": " ".join(cast(list[str], declared["gate"])),
        "argv": declared["gate"],
        "definition_oid": oid,
        "toolchain_digest": None,
        "sandbox": None,
        "timeout_s": declared.get("timeout_s", 900),
    }
    mode = approval(receipt)
    if mode is None or (mode == "gate" and declared.get("acceptance", "review") != "gate"):
        raise ValueError("no matching approval")
    receipt["contract"]["approval"] = mode
    receipt["gate"]["sandbox"] = "none"
    receipt["gate"]["paths"] = gate_paths(root, cast(list[str], declared["gate"]))
    return reason(receipt, "ready")


def freeze(request: Request, directory: Path, registry: Registry) -> Verification:
    receipt: Verification = {
        "v": 1,
        "assignment": {
            "id": directory.name,
            "previous_session": request.previous_session,
            "brief_sha256": hashlib.sha256(Path(request.brief).read_bytes()).hexdigest(),
        },
        "contract": None,
        "base": None,
        "candidate": None,
        "gate": None,
        "checks": [],
        "probes": None,
        "review": None,
        "disposition": "unverified",
        "reason": "no Git repository",
        "isolation": "none",
        "verifier": "same-user supervisor child",
    }
    try:
        if request.previous_session:
            scoped, previous = registry.locate(request.previous_session)
            prior = scoped.read(previous, "result.json").get("verification")
            if not prior or prior.get("v") != 1:
                raise ValueError("previous assignment unavailable")
            receipt["assignment"]["id"] = prior["assignment"]["id"]
        receipt["base"] = candidate.base(request.cwd)
        return contract(receipt)
    except FileNotFoundError:
        return reason(receipt, "no matching approval")
    except ValueError as exc:
        return reason(receipt, str(exc) if receipt["base"] else "no Git repository")
    except (OSError, KeyError, TypeError, AttributeError):
        return reason(receipt, "invalid verification prerequisite")


def protected(path: str, scope: list[str]) -> bool:
    parts = path.casefold().split("/")
    return bool(
        set(parts) & PROTECTED
        or any(p in RECIPES or p.endswith((".lock", ".toml", ".yaml", ".yml")) or p.startswith(("test_", ".env")) for p in parts)
        or not any(path == p or (p.endswith("/") and path.startswith(p)) for p in scope)
    )


def gate_paths(root: Path, argv: list[str]) -> list[str]:
    paths = []
    for arg in argv:
        try:
            path = (root / arg).resolve()
            if path.is_relative_to(root) and path.is_file():
                paths.append(str(path.relative_to(root)))
        except OSError:
            continue
    return paths


def complete(receipt: Verification, result: Session, request: Request, registry: Registry, directory: Path) -> Verification:
    """One approved gate after the final attempt; gate facts never change worker execution state."""
    value = receipt["base"]
    if not value:
        return receipt
    try:
        if fault := registry.verification_phase(directory):
            raise ValueError(fault)
        captured = candidate.capture(value)
        receipt = Verification(receipt, candidate=captured)
        now = candidate.base(request.cwd)
        if any(now[k] != value[k] for k in ("root", "git_dir", "commit", "tree", "branch")):
            return reason(receipt, "base changed", "superseded")
        for condition, detail in (
            (request.role != "build", "verification requires build role"),
            (result["state"] != "done" or result.get("git_violation") or result.get("persistence_errors"), "execution evidence uncertain"),
            (any(s["error"] or s["survivors"] for a in result.get("attempts", []) for s in a.get("stops", [])), "worker custody uncertain"),
            (receipt["reason"] != "ready", receipt["reason"]),
        ):
            if condition:
                raise ValueError(detail)
        if not approved(receipt):
            raise ValueError("approval changed")
        scope = cast(list[str], (receipt["contract"] or {})["scope"])
        gate_files = cast(list[str], (receipt["gate"] or {}).get("paths", []))
        receipt["protected_paths"] = [
            str(c["path"]) for c in captured["changes"] if protected(str(c["path"]), scope) or c["path"] in gate_files
        ]
        if receipt["protected_paths"]:
            return reason(receipt, "scope violation " + ", ".join(receipt["protected_paths"]), "rejected")
        receipt = run_gate(receipt, registry, directory, worker_env(request.cwd))
        after = candidate.capture(value)
        receipt["after_tree"] = after["tree"]
        if after["tree"] != captured["tree"]:
            raise ValueError("candidate changed during verification")
        if not approved(receipt):
            raise ValueError("approval changed")
        if registry.read(directory, "state.json").get("stop_requested"):
            raise ValueError("verification cancelled")
        return receipt
    except Exception as exc:
        return reason(receipt, str(exc) if isinstance(exc, ValueError) else "verification unavailable: " + type(exc).__name__)


def check_outcome(result: Result, receipt: Verification, cancelled: bool, custody: bool) -> Verification:
    for condition, detail in (
        (result.timed_out == "stopped" or cancelled, "verification cancelled"),
        (result.timed_out, "gate timed out"),
        (result.signal, "gate killed by signal"),
        (result.exec_errno or result.returncode == 127, "gate could not start"),
        (not custody or result.returncode is None, "verifier custody uncertain"),
    ):
        if condition:
            return reason(receipt, detail)
    if result.returncode:
        return reason(receipt, str((receipt["gate"] or {})["name"]) + f" exit {result.returncode}", "rejected")
    mode = (receipt["contract"] or {})["approval"]
    return reason(
        receipt, "gate passed" if mode == "gate" else "gate passed, review required", "accepted" if mode == "gate" else "unverified"
    )


def cleanup(owned: OwnedProcess) -> bool:
    observed = observe_tree(owned)
    if observed == "alive":
        stop_pid(owned.pid, owned.start, grace=1)
    elif observed == "group_left":
        for process in table().values():
            if process.pgid == owned.pgid:
                stop_pid(process.pid, process.start, grace=1)
    return observe_tree(owned) == "gone"


def cancelled_tree(registry: Registry, directory: Path) -> Stopped:
    """The stop flag is already durable; wait for the supervisor's registered-tree cleanup."""
    deadline = time.monotonic() + 8
    pending = registry.read(directory, "state.json").get("verifier")
    native = pending
    while pending and time.monotonic() < deadline:
        time.sleep(0.05)
        pending = registry.read(directory, "state.json").get("verifier")
    reports: list[StoppedProcess] = []
    if native:
        owned = OwnedProcess(native["pid"], native["pgid"], native["start"], native["boot"])
        reports.append({"kind": "verifier", "identity": native, "observation": observe_tree(owned), "survivors": []})
    left = registry.read(directory, "state.json").get("verifier_survivors", [])
    return {"processes": reports, "survivors": left, "uncertain": bool(pending or left)}


def watch_cancel(registry: Registry, directory: Path, cancelled: threading.Event, finished: threading.Event) -> None:
    while not finished.wait(0.05):
        try:
            if not registry.read(directory, "state.json").get("stop_requested"):
                continue
        except (OSError, ValueError):
            pass
        cancelled.set()
        return


def logged_gate(
    gate: Record,
    root: str,
    path: Path,
    registered: Callable[[OwnedProcess], None],
    cancelled: threading.Event,
    check: Record,
    env: dict[str, str],
) -> Result:
    digest, seen, complete = hashlib.sha256(), 0, False
    began = time.monotonic()
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "wb") as log:

            def output(data: bytes) -> None:
                nonlocal seen
                digest.update(data)
                log.write(data[: max(0, (1 << 20) - seen)])
                seen += len(data)

            result = run_registered(
                cast(list[str], gate["argv"]),
                registered=registered,
                env=env,
                cwd=root,
                timeout=cast(int, gate["timeout_s"]),
                on_line=output,
                stop=cancelled,
                grace=1,
                max_line=65536,
            )
            complete = True
            return result
    finally:
        check.update(
            elapsed_ms=round((time.monotonic() - began) * 1000),
            log_sha256=digest.hexdigest(),
            log_cut=seen > 1 << 20,
            log_complete=complete,
        )


def run_gate(receipt: Verification, registry: Registry, directory: Path, env: dict[str, str]) -> Verification:
    gate = cast(Record, receipt["gate"])
    cancelled, finished = threading.Event(), threading.Event()
    owned: list[OwnedProcess] = []
    check: Record = {
        "name": gate["name"],
        "outcome": "unchecked",
        "rc": None,
        "signal": None,
        "started_at": time.time(),
        "elapsed_ms": 0,
        "tests": None,
    }
    receipt["checks"] = [check]

    def registered(process: OwnedProcess) -> None:
        owned.append(process)
        with _MUTEX, registry.lock(directory):
            state = registry.read(directory, "state.json")
            if state.get("stop_requested"):
                raise ValueError("verification cancelled")
            state.update(verifier=asdict(process), verification_started_at=time.time())
            registry.put(directory, "state.json", state)

    watcher = threading.Thread(target=watch_cancel, args=(registry, directory, cancelled, finished), daemon=True)
    watcher.start()
    try:
        result = logged_gate(
            gate, str((receipt["base"] or {})["root"]), registry.file(directory, "verify.log"), registered, cancelled, check, env
        )
        registry.update(directory, verifier_survivors=list(result.survivors))
        custody = all(observe_tree(process) == "gone" for process in owned) and not result.survivors
        check.update(
            rc=result.returncode,
            signal=result.signal,
            exec_errno=result.exec_errno,
            survivors=list(result.survivors),
            outcome="passed" if result.returncode == 0 and not result.timed_out and custody else "failed",
        )
        receipt = check_outcome(result, receipt, cancelled.is_set(), custody)
        if receipt["disposition"] == "unverified" and check["outcome"] != "passed":
            check["outcome"] = "unchecked"
    except Exception as exc:
        receipt = reason(receipt, str(exc) if isinstance(exc, ValueError) else "gate could not start: " + type(exc).__name__)
    finally:
        finished.set()
        watcher.join(timeout=1)
        for process in owned:
            if cleanup(process) and not check.get("survivors"):
                registry.update(directory, verifier=None)
            else:
                receipt = reason(receipt, "verifier custody uncertain")
    return receipt


def current(row: Session) -> Session:
    """Revalidate only explicit inspection/acceptance consumers; historical lists never scan checkouts."""
    receipt = row.get("verification")
    if not receipt or receipt.get("v") != 1:
        return Session(row, verification=None)
    try:
        value, captured = receipt["base"], receipt["candidate"]
        if not value or not captured:
            return row
        now = candidate.base(str(value["root"]))
        if any(now[k] != value[k] for k in ("root", "git_dir", "commit", "tree", "branch")):
            return Session(row, verification=reason(receipt, "base changed", "superseded"))
        if candidate.capture(value)["tree"] != receipt.get("after_tree", captured["tree"]) or (
            receipt["contract"] and not approved(receipt)
        ):
            return Session(row, verification=reason(receipt, "candidate or approval changed", "superseded"))
        if receipt["disposition"] == "accepted" and (
            not receipt["checks"]
            or any(
                c.get("outcome") != "passed" or c.get("rc") != 0 or c.get("signal") or not c.get("log_complete") for c in receipt["checks"]
            )
        ):
            raise ValueError("missing required check evidence")
        return row
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return Session(row, verification=reason(receipt, "current identity unavailable"))
