"""One detached supervisor per run. No service, restart loop or inherited pipes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from pathlib import Path
from typing import Literal, cast, override

import any_agent as agent
from any_agent.activity import Timeline, encode
from any_agent.classify import UnsupportedModel
from any_agent.events import HarnessEvent, Msg
from any_agent.procs import Worker
from child_env import scrub
from stream_proc import OwnedProcess, observe_owned, stop_pid

from . import evidence, git, harnesses, policy, routing
from .environment import LAUNCHER_ENV, without_launcher_env, worktree_env
from .process import invoke
from .records import Outcome, SavedSummary, Stopped, StoppedProcess, StopReport
from .registry import _MUTEX, Registry, Request, Session, identity, owner_label, token_counts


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
                proc = invoke(
                    subprocess.Popen,
                    [sys.executable, "-m", "delegate.worker", str(directory)],
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    env=env,
                    start_new_session=True,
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


def attempt_result(final: agent.AttemptResult, guard: policy.Filter, version: str) -> Session:
    summary, raw = final.summary, final.raw
    why = final.outcome.classification
    if why and why.reason == "secrets" and guard.hit:
        why = why._replace(reason=guard.hit.reason)
    version = summary.harness_version or version
    if isinstance(why, UnsupportedModel):
        why = why._replace(
            detail=f"model unsupported by {why.harness} {version or 'unknown'}; upgrade: {why.upgrade}; then retry\n{why.detail}"
        )
    ref_value = summary.res.get("ref")
    used = summary.usage() or agent.Usage()
    has_summary = any(
        (
            summary.text,
            summary.tail,
            summary.rc is not None,
            ref_value,
            used.input is not None,
            used.cached is not None,
            used.output is not None,
        )
    )
    result: Session = {
        "state": final.outcome.state,
        "outcome": cast(Outcome, why._asdict())
        if why
        else ({"reason": final.outcome.reason, "detail": final.outcome.detail} if final.outcome.reason else None),
        "tokens": token_counts(used),
        "usage_incomplete": used.incomplete,
        "actual_model": summary.model,
        "actual_effort": summary.effort,
        "harness_version": version,
        "raw_rc": raw.rc if raw else None,
        "stop": raw.stop if raw else None,
        "timed_out": raw.timed_out if raw else False,
        "vendor_ref": ref_value if isinstance(ref_value, str) else None,
        "transcript": {"path": final.transcript.path, "unavailable": final.transcript.reason or None},
        "problems": [f"post-processing failed: {p.error}" for p in final.problems],
        "attempt_problems": [{"stage": p.stage, "type": type(p.error).__name__, "error": str(p.error)} for p in final.problems],
    }

    if has_summary:
        result["summary"] = cast(SavedSummary, asdict(summary))
    return result


def model_effort(harness: agent.Harness, model: str, effort: str) -> str:
    levels = harness.effort_levels(model)
    if levels is None or not effort:
        return effort
    order = ("low", "medium", "high")
    offered = [level for level in order if level in levels]
    if not offered:
        raise ValueError(f"model {model!r} offers no role effort level")
    # Nearest low/medium/high level wins; ties prefer lower effort, never vendor-only levels.
    return min(offered, key=lambda level: abs(order.index(level) - order.index(effort)))


def launch_spec(harness: agent.Harness, request: Request, state: Session, env: dict[str, str], exe: str, brief: str) -> agent.LaunchSpec:
    extras = policy.inputs(request)
    spec = harness.launch_spec(
        agent.LaunchInputs(
            exe=exe,
            cwd=request.cwd,
            model=request.model,
            effort=model_effort(harness, request.model, request.effort),
            prompt=policy.RULES + policy.instructions(request.cwd, request.write) + "\n" + brief,
            env=env,
            session=state["attempt_id"],
            write=request.write,
            sandbox=request.sandbox,
            resume=request.resume,
            access_policy=extras.get("access_policy"),
            access=extras.get("access", []),
            settings=extras.get("settings", ""),
        )
    )
    # Claude/OpenCode still emit empty model/effort flags; keep their native defaults.
    for flag, value in (("-m", request.model), ("--model", request.model), ("--variant", request.effort), ("--effort", request.effort)):
        if not value and flag in spec.argv:
            index = spec.argv.index(flag)
            del spec.argv[index : index + 2]
    return spec


def run_attempt(
    registry: Registry,
    directory: Path,
    request: Request,
    state: Session,
    sink: ActivitySink,
    brief: str,
    pending: list[BaseException] | None = None,
) -> Session:
    env = worktree_env(scrub(dict(os.environ), drop=LAUNCHER_ENV), request.cwd)
    harness = harnesses.make(request.harness, env, registry.safe(Path(request.harness_root)))
    errors: list[str] = []
    hooks = agent.RunHooks(unattended=False)
    result: Session = {
        "attempt_id": state["attempt_id"],
        "harness": request.harness,
        "model": request.model,
        "effort": request.effort,
        "sandbox": state.get("sandbox", ""),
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

    def execute() -> agent.RunOutcome:
        exe = request.exe
        if not exe:
            ready, detail, probe = harnesses.ready(request.harness, request.model, env)
            result["harness_version"] = probe.version or ""
            result["harness_update"] = asdict(probe.harness_version) if probe.harness_version else None
            exe = probe.executable or ""
            if not ready:
                result["outcome"] = {"reason": "unavailable", "detail": detail}
                raise ValueError("harness not ready: " + detail)
        spec = launch_spec(harness, request, state, env, exe, brief)
        launch_env = dict(spec.env)
        env.clear()
        env.update(launch_env)
        return agent.run(harness, spec, request.timeout, hooks, live=sink, policy=guard)

    def project(final: agent.AttemptResult) -> None:
        unavailable = result.get("outcome")
        result.update(attempt_result(final, guard, result.get("harness_version", "")))
        if unavailable and unavailable["reason"] == "unavailable" and result["state"] == "failed":
            result["outcome"] = unavailable
        result.update(
            stops=[cast(StopReport, asdict(report)) for report in hooks.stops],
            persistence_errors=errors,
            activity_capped=sink.capped,
            ended_at=time.time(),
            policy_findings=guard.findings,
            problems=result["problems"] + evidence.policy_problems(guard.findings),
        )

    def persist(final: agent.AttemptResult) -> None:
        project(final)
        registry.put(directory, "attempt-" + state["attempt_id"] + ".json", result)

    final = finish(harness, execute, env, sink, guard, persist, pending)
    reconcile_attempt(registry, directory, result, final, project)
    return result


def reconcile_attempt(
    registry: Registry,
    directory: Path,
    result: Session,
    final: agent.AttemptResult | None,
    project: Callable[[agent.AttemptResult], None],
) -> None:
    if final is not None and any(p.stage == "persist" for p in final.problems):
        landed = attempt_landed(registry, directory, result)
        project(final)
        result["persistence_errors"].extend(f"persist: {p.error}" for p in final.problems if p.stage == "persist")
        if not landed:
            result["state"] = "unknown"
    elif final is None and not attempt_landed(registry, directory, result):
        result["state"] = "unknown"


def attempt_landed(registry: Registry, directory: Path, result: Session) -> bool:
    """An uncertain write is evidence to reconcile, never permission to replay it."""
    try:
        return registry.read(directory, "attempt-" + result["attempt_id"] + ".json") == result
    except (OSError, ValueError):
        return False


def finish(
    harness: agent.Harness,
    execute: Callable[[], agent.RunOutcome],
    env: dict[str, str],
    sink: ActivitySink,
    guard: policy.Filter,
    persist: Callable[[agent.AttemptResult], None],
    pending: list[BaseException] | None,
) -> agent.AttemptResult | None:
    try:
        return agent.finish_attempt(harness, execute, env, answer=lambda: sink.final_text if not guard.hit else "", persist=persist)
    except BaseException as exc:
        if pending is None:
            raise
        pending.append(exc)
        return None


def execute(directory: Path) -> None:
    registry = Registry()
    if directory != registry.path(directory.name):
        raise ValueError("session outside parent scope")
    with _MUTEX, registry.lock(directory):
        state: Session = registry.read(directory, "state.json")
        if state["state"] != "launching" or state.get("stop_requested"):
            return
        state.update(supervisor=identity(os.getpid()), started_at=time.time())
        registry.put(directory, "state.json", state)
    request = registry.request(directory)
    before = git.snapshot(request.cwd, files=not request.write)
    brief = registry.safe(Path(request.brief)).read_text()
    sink = ActivitySink(registry, directory, state["attempt_id"], request.activity_cap)
    attempts = []
    pending: list[BaseException] = []
    while True:
        if not request.harness_root:
            request = replace(request, harness_root=str(directory / ("opencode-" + state["attempt_id"])))
            registry.put(directory, "request.json", asdict(request))
        result = run_attempt(registry, directory, request, state, sink, brief, pending)
        attempts.append(result)
        with _MUTEX, registry.lock(directory):
            current = registry.read(directory, "state.json")
            unsafe = result["state"] == "unknown" or any(r["survivors"] or r["error"] for r in result["stops"])
            if current.get("stop_requested"):
                result["state"] = "unknown" if unsafe else "stopped"
                break
            if unsafe:
                result["state"] = "unknown"
                break
            if pending or result["state"] == "unknown":
                break
            if not request.fallback or (result.get("outcome") or {}).get("reason") not in routing.LIMITS | {"unavailable"}:
                break
            pair, *remaining = request.fallback
            request = replace(routing.apply(request, pair), fallback=tuple(remaining))
            state = Session(
                current,
                attempt_id=uuid.uuid4().hex,
                vendor_ref=None,
                worker=None,
                state="launching",
                sandbox=request.sandbox if request.harness == "codex" else "",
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
    publish(registry, directory, request, before, sink, attempts, result)
    if pending:
        raise pending[0]


def publish(
    registry: Registry,
    directory: Path,
    request: Request,
    before: Mapping[str, object],
    sink: ActivitySink,
    attempts: list[Session],
    result: Session,
) -> None:
    after = git.snapshot(request.cwd, files=not request.write)
    git_violation = git.refs_changed(before, after)
    policy_findings = [finding for attempt in attempts for finding in attempt.get("policy_findings", [])]
    problems = list(
        dict.fromkeys(
            p
            for attempt in attempts
            for p in attempt.get("problems", [])
            if p not in evidence.policy_problems(attempt.get("policy_findings", []))
        )
    )
    problems += [p for p in evidence.problems(registry.activity(directory.name), policy_findings) if p not in problems]
    if not request.write:
        problems = git.change_problems(before, after) + problems
    result = Session(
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


def notify(row: Session) -> None:
    """Best effort desktop notice; a failure never changes the session."""
    if sys.platform != "darwin" or os.environ.get("DELEGATE_NOTIFY") == "0":
        return
    text = f"{row['state']} · {owner_label(row)}".replace("\\", "").replace('"', "'")
    title = (row.get("title") or row["session_id"][:8]).replace("\\", "").replace('"', "'")
    try:
        script = f'display notification "{text}" with title "Delegate: {title}"'
        invoke(subprocess.run, ["osascript", "-e", script], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def stop(session: str) -> Stopped:
    registry, directory = Registry().locate(session)
    with _MUTEX, registry.lock(directory):
        state = registry.read(directory, "state.json")
        state.update(stop_requested=True, updated_at=time.time())
        registry.put(directory, "state.json", state)
    reports: list[StoppedProcess] = []
    survivors: set[int] = set()
    keys: tuple[Literal["supervisor", "worker"], ...] = ("supervisor", "worker")
    for key in keys:
        # Re-read: registration may have committed immediately before stop acquired the lock.
        current = registry.read(directory, "state.json")
        raw = current.get("supervisor") if key == "supervisor" else current.get("worker")
        if not raw:
            continue
        owned = OwnedProcess(raw["pid"], raw["pgid"], raw["start"], raw["boot"])
        seen = observe_owned(owned)
        left = stop_pid(owned.pid, owned.start) if seen.kind == "matching" else ()
        survivors.update(left)
        reports.append({"kind": key, "identity": raw, "observation": seen.kind, "survivors": list(left)})
    unknown = any(r["observation"] == "unknown" for r in reports)
    report: Stopped = {"processes": reports, "survivors": sorted(survivors), "uncertain": unknown}
    registry.update(directory, stop_report=report)
    return report


if __name__ == "__main__":
    execute(Path(sys.argv[1]).absolute())
