"""One detached supervisor per run. No service, restart loop or inherited pipes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import asdict, replace
from pathlib import Path
from typing import override

import any_agent as agent
from any_agent.activity import Timeline, encode
from any_agent.events import HarnessEvent, Msg
from any_agent.procs import Worker
from child_env import scrub
from stream_proc import OwnedProcess, observe_owned, stop_pid

from . import evidence, git, harnesses, policy, routing
from .environment import LAUNCHER_ENV, without_launcher_env
from .registry import _MUTEX, Record, Registry, Request, identity, owner_label, token_counts


def spawn(request: Request) -> str:
    registry = Registry()
    directory = registry.create(request)
    env = without_launcher_env(dict(os.environ))
    env["DELEGATE_DATA_DIR"] = str(registry.root)
    env["CLAUDE_CODE_SESSION_ID"] = registry.parent
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    try:
        with _MUTEX, registry.lock(directory):
            with registry.file(directory, "stdout.log").open("ab") as out, registry.file(directory, "stderr.log").open("ab") as err:
                proc = subprocess.Popen(
                    [sys.executable, "-m", "delegate.worker", str(directory)],
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    env=env,
                    start_new_session=True,
                    close_fds=True,
                )
            state = registry.read(directory, "state.json")
            state["supervisor"] = identity(proc.pid)
            registry.put(directory, "state.json", state)
        # Reap only our child; daemon thread owns no pipe and cannot keep the caller alive.
        threading.Thread(target=proc.wait, daemon=True).start()
    except Exception as exc:
        registry.update(directory, state="unknown", launch_error=str(exc))
        raise
    return directory.name


class ActivitySink(agent.NullSink):
    def __init__(self, registry: Registry, directory: Path, attempt: str, cap: int) -> None:
        self.path = registry.file(directory, "activity.jsonl")
        self.timeline = Timeline(scope=attempt + ":", output_cap=1500)
        self.cap = cap
        self.size = 0
        self.capped = False
        self.errors: list[str] = []
        self.final_text = ""
        self.mutex = threading.Lock()
        self.path.touch(mode=0o600)

    @override
    def feed(self, e: HarnessEvent) -> None:
        # Pump callbacks must never raise. Persistence trouble is carried in the result.
        with self.mutex:
            if isinstance(e, Msg) and e.final and e.text:
                self.final_text = e.text
            try:
                for item in self.timeline.add(e, time.time()):
                    line = (encode(item) + "\n").encode()
                    if self.size + len(line) > self.cap:
                        self.capped = True
                        continue
                    with self.path.open("ab") as output:
                        output.write(line)
                        output.flush()
                    self.size += len(line)
            except Exception as exc:
                if not self.errors:
                    self.errors.append(str(exc))


def outcome(raw: agent.RunOutcome) -> agent.Outcome | None:
    summary = raw.summary
    facts = summary.facts | {"secret": raw.secret, "net_up": not raw.net}
    if raw.watch.why or raw.stop == "stall":
        facts.update(watchdog=raw.watch.why or "hung", msg=raw.watch.msg)
    why = agent.classify(summary.rc, summary.vendor, summary.stderr, raw.timed_out, summary.work, facts) if summary.check else None
    if raw.stop == "answer" and why and why.reason == "killed" and summary.stands and not raw.timed_out:
        return None
    return why


def transcript(harness: agent.Harness, env: dict[str, str], ref: str | None, problems: list[str]) -> Record:
    try:
        harness.export(env)
        path = harness.transcript(ref)
        if path and Path(path).is_file():
            return {"path": path, "unavailable": None}
        return {"path": None, "unavailable": "harness supplied no existing transcript"}
    except Exception as exc:
        problems.append(f"post-processing failed: {exc}")
        return {"path": None, "unavailable": f"export: {exc}"}


def attempt_result(raw: agent.RunOutcome, guard: policy.Filter) -> Record:
    summary = raw.summary
    why = outcome(raw)
    if why and why.reason == "secrets" and guard.hit:
        why = why._replace(reason=guard.hit.reason)
    ref_value = summary.res.get("ref")
    used = summary.usage() or agent.Usage()
    return {
        "state": "failed" if why else "done",
        "outcome": why._asdict() if why else None,
        "summary": asdict(summary),
        "tokens": token_counts(used),
        "usage_incomplete": used.incomplete,
        "actual_model": summary.model,
        "actual_effort": summary.effort,
        "harness_version": summary.harness_version,
        "raw_rc": raw.rc,
        "stop": raw.stop,
        "timed_out": raw.timed_out,
        "vendor_ref": ref_value if isinstance(ref_value, str) else None,
    }


def attempt_error(result: Record, exc: BaseException, sink: ActivitySink, guard: policy.Filter) -> None:
    result["error"] = f"{type(exc).__name__}: {exc}"
    text = result.get("summary", {}).get("text") or sink.final_text
    if isinstance(exc, Exception) and text and not guard.hit:
        result.update(state="done", outcome=None)
        result.setdefault("summary", asdict(agent.Summary(text=text)))
        result["problems"].append(f"post-processing failed: {exc}")
        result["transcript"] = {"path": None, "unavailable": f"post-processing failed: {exc}"}


def launch_spec(harness: agent.Harness, request: Request, state: Record, env: dict[str, str], exe: str, brief: str) -> agent.LaunchSpec:
    spec = harness.launch_spec(
        agent.LaunchInputs(
            exe=exe,
            cwd=request.cwd,
            model=request.model,
            effort=request.effort,
            prompt=policy.RULES + policy.instructions(request.cwd, request.write) + "\n" + brief,
            env=env,
            session=state["attempt_id"],
            write=request.write,
            sandbox=request.sandbox,
            resume=request.resume,
            **policy.inputs(request),
        )
    )
    # Empty strings mean the CLI's native defaults, including generic OpenCode.
    for flag, value in (("-m", request.model), ("--model", request.model), ("--variant", request.effort), ("--effort", request.effort)):
        if not value and flag in spec.argv:
            index = spec.argv.index(flag)
            del spec.argv[index : index + 2]
    return spec


def run_attempt(registry: Registry, directory: Path, request: Request, state: Record, sink: ActivitySink, brief: str) -> Record:
    """Run exactly one candidate; preserve its outcome before any fallback."""
    env = scrub(dict(os.environ), drop=LAUNCHER_ENV)
    harness = harnesses.make(request.harness, env, registry.safe(Path(request.harness_root)))
    errors: list[str] = []
    hooks = agent.RunHooks(unattended=False)
    result: Record = {
        "attempt_id": state["attempt_id"],
        "harness": request.harness,
        "model": request.model,
        "effort": request.effort,
        "state": "failed",
        "problems": [],
        "transcript": {"path": None, "unavailable": "run did not finish"},
    }

    def started(worker: Worker) -> None:
        with _MUTEX, registry.lock(directory):
            current = registry.read(directory, "state.json")
            if current.get("stop_requested"):
                raise RuntimeError("stop requested before registration")
            current.update(
                worker=asdict(worker), state="running", updated_at=time.time(), vendor_ref=harness.evidence.ref or current["vendor_ref"]
            )
            registry.put(directory, "state.json", current)

    def ref(value: str) -> None:
        try:
            registry.update(directory, vendor_ref=value)
        except Exception as exc:
            errors.append(f"ref: {exc}")

    hooks.started, hooks.ref = started, ref
    guard = policy.Filter(read_only=not request.write, after_fact=request.harness in ("codex", "pi"))
    try:
        exe = request.exe
        if not exe:
            ready, detail, exe = harnesses.ready(request.harness, request.model, env)
            if not ready:
                result["outcome"] = {"reason": "unavailable", "detail": detail}
                raise ValueError("harness not ready: " + detail)
        spec = launch_spec(harness, request, state, env, exe, brief)
        raw = agent.run(harness, spec, request.timeout, hooks, live=sink, policy=guard)
        result.update(attempt_result(raw, guard))
        result["transcript"] = transcript(harness, spec.env, result["vendor_ref"] or harness.evidence.ref, result["problems"])
    except BaseException as exc:
        attempt_error(result, exc, sink, guard)
    finally:
        try:
            harness.cleanup()
        except Exception as exc:
            errors.append(f"cleanup: {exc}")
    result.update(
        stops=[asdict(report) for report in hooks.stops], persistence_errors=errors, activity_capped=sink.capped,
        ended_at=time.time(), policy_findings=guard.findings, problems=result["problems"] + evidence.policy_problems(guard.findings),
    )
    return result


def execute(directory: Path) -> None:
    registry = Registry()
    if directory != registry.path(directory.name):
        raise ValueError("session outside parent scope")
    with _MUTEX, registry.lock(directory):
        state: Record = registry.read(directory, "state.json")
        if state["state"] != "launching" or state.get("stop_requested"):
            return
        state.update(supervisor=identity(os.getpid()), started_at=time.time())
        registry.put(directory, "state.json", state)
    request = Request(**registry.read(directory, "request.json"))
    before = git.snapshot(request.cwd, files=not request.write)
    brief = registry.safe(Path(request.brief)).read_text()
    sink = ActivitySink(registry, directory, state["attempt_id"], request.activity_cap)
    attempts = []
    while True:
        if not request.harness_root:
            request = replace(request, harness_root=str(directory / ("opencode-" + state["attempt_id"])))
            registry.put(directory, "request.json", asdict(request))
        result = run_attempt(registry, directory, request, state, sink, brief)
        attempts.append(result)
        registry.put(directory, "attempt-" + state["attempt_id"] + ".json", result)
        with _MUTEX, registry.lock(directory):
            current = registry.read(directory, "state.json")
            unsafe = any(r["survivors"] or r["error"] for r in result["stops"])
            if current.get("stop_requested"):
                result["state"] = "unknown" if unsafe else "stopped"
                break
            if unsafe:
                result["state"] = "unknown"
                break
            if not request.fallback or (result.get("outcome") or {}).get("reason") not in routing.LIMITS | {"unavailable"}:
                break
            pair, *remaining = request.fallback
            request = replace(routing.apply(request, pair), fallback=tuple(remaining))
            state = dict(
                current,
                attempt_id=uuid.uuid4().hex,
                vendor_ref=None,
                worker=None,
                state="launching",
                requested_model=request.model,
                requested_effort=request.effort,
            )
            registry.put(directory, "request.json", asdict(request))
            registry.put(directory, "state.json", state)
        sink.timeline = Timeline(scope=state["attempt_id"] + ":", output_cap=1500)
        sink.final_text = ""
        brief += (
            "\nPrevious unavailable or quota-limited attempt (may have changed files): inspect existing work before continuing.\n"
            + json.dumps(result)
        )
    after = git.snapshot(request.cwd, files=not request.write)
    git_violation = git.refs_changed(before, after)
    policy_findings = [finding for attempt in attempts for finding in attempt.get("policy_findings", [])]
    problems = list(dict.fromkeys(
        p for attempt in attempts for p in attempt.get("problems", [])
        if p not in evidence.policy_problems(attempt.get("policy_findings", []))
    ))
    problems += [p for p in evidence.problems(registry.activity(directory.name), policy_findings) if p not in problems]
    if not request.write:
        problems = git.change_problems(before, after) + problems
    result = dict(
        result,
        session_id=directory.name,
        parent_id=registry.parent,
        attempts=attempts,
        git_before=before,
        git_after=after,
        git_violation=git_violation,
        persistence_errors=result["persistence_errors"] + sink.errors,
        policy_findings=list(dict.fromkeys(policy_findings)),
        problems=problems,
    )
    registry.finish(directory, result)
    notify(registry.status(directory.name))


def notify(row: Record) -> None:
    """Best effort desktop notice; a failure never changes the session."""
    if sys.platform != "darwin" or os.environ.get("DELEGATE_NOTIFY") == "0":
        return
    text = f"{row['state']} · {owner_label(row)}".replace("\\", "").replace('"', "'")
    title = (row.get("title") or row["session_id"][:8]).replace("\\", "").replace('"', "'")
    try:
        script = f'display notification "{text}" with title "Delegate: {title}"'
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def stop(session: str) -> Record:
    registry, directory = Registry().locate(session)
    with _MUTEX, registry.lock(directory):
        state = registry.read(directory, "state.json")
        state.update(stop_requested=True, updated_at=time.time())
        registry.put(directory, "state.json", state)
    reports = []
    survivors: set[int] = set()
    for key in ("supervisor", "worker"):
        # Re-read: registration may have committed immediately before stop acquired the lock.
        raw = registry.read(directory, "state.json").get(key)
        if not raw:
            continue
        owned = OwnedProcess(**raw)
        seen = observe_owned(owned)
        left = stop_pid(owned.pid, owned.start) if seen.kind == "matching" else ()
        survivors.update(left)
        reports.append({"kind": key, "identity": raw, "observation": seen.kind, "survivors": list(left)})
    unknown = any(r["observation"] == "unknown" for r in reports)
    report: Record = {"processes": reports, "survivors": sorted(survivors), "uncertain": unknown}
    registry.update(directory, stop_report=report)
    return report


if __name__ == "__main__":
    execute(Path(sys.argv[1]).absolute())
