"""One detached supervisor per run. No service, restart loop or inherited pipes."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import asdict, replace
from pathlib import Path
from typing import Literal, cast

import any_agent as agent
from any_agent.activity import Timeline
from any_agent.procs import Worker
from stream_proc import OwnedProcess, observe_owned, stop_pid

from . import evidence, git, harnesses, hosts, lanes, ledger, limits, policy, policy_blocks, projects, routes, routing, verification
from .activity import ActivitySink, redact
from .attempt import attempt_result, model_effort
from .environment import without_launcher_env, worker_env
from .process import invoke
from .records import ProcessIdentity, Stopped, StoppedProcess, StopReport, Verification, updated
from .registry import _MUTEX, Registry, Request, Session, identity, observation, owner_label


def spawn(request: Request) -> str:
    projects.admit(request, routing.settings()[3])
    registry = Registry()
    directory = registry.create(request)
    env = without_launcher_env(dict(os.environ))
    env["DELEGATE_DATA_DIR"] = str(registry.root)
    env["DELEGATE_PARENT_ID"] = registry.parent
    env["DELEGATE_HOST_KIND"] = registry.host
    host = hosts.detect(os.environ)
    if host and host.host_session_id:
        env["DELEGATE_HOST_SESSION_ID"] = host.host_session_id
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
            state["liveness"]["supervisor"] = identity(proc.pid)
            registry.put(directory, "state.json", state)
        # Reap only our child; daemon thread owns no pipe and cannot keep the caller alive.
        threading.Thread(target=proc.wait, daemon=True).start()
    except Exception as exc:
        registry.update(directory, liveness={"state": "unknown", "launch_error": str(exc)})
        raise
    return directory.name


def launch_spec(harness: agent.Harness, request: Request, state: Session, env: dict[str, str], exe: str, brief: str) -> agent.LaunchSpec:
    settings = routing.settings()
    lane = projects.admit(request, settings[3])
    if request.requested and (request.harness, request.model) != routing.resolve(request.requested):
        raise ValueError(f"explicit model {request.requested} cannot launch as {request.harness}:{request.model}")
    extras = policy.inputs(request)
    pin = policy.brief_instruction(request.brief)
    config = lanes.load()
    budget = ledger.remaining(Registry(), request, config) if config else None
    spec = harness.launch_spec(
        agent.LaunchInputs(
            exe=exe,
            cwd=request.cwd,
            model=request.model,
            effort=model_effort(harness, request.model, request.effort),
            prompt=policy.RULES + policy.instructions(request.cwd, request.write) + "\n" + brief,
            system=pin,
            env=lanes.launch_env(lane, env) if lane else env,
            auth=lane.kind if lane else "subscription",
            api_key_env=lane.env if lane else "",
            budget_usd=float(budget) if budget is not None else None,
            session=state["liveness"]["attempt_id"],
            write=request.write,
            sandbox=request.sandbox,
            resume=request.resume,
            access_policy=extras.get("access_policy"),
            read_roots=extras.get("read_roots", ()),
        )
    )

    # All worker/lane and vendor scrubs have finished; this env belongs only to the child.
    if (cap := settings[4].resolve(request.harness, request.model)) is not None:
        spec.env[harnesses.ADAPTERS[request.harness].context_env] = str(cap)
    return spec


def resolve_exe(request: Request, env: dict[str, str], result: Session) -> str:
    lane = projects.admit(request, routing.settings()[3])
    probe_env = dict(env)
    if lane and lane.env and os.environ.get(lane.env):
        probe_env[lane.env] = lanes.PRESENCE
    ready, detail, probe = routing.ready_model((request.harness, request.model), probe_env, lane)
    result["result"]["harness_version"] = probe.version or ""
    result["result"]["harness_update"] = asdict(probe.harness_version) if probe.harness_version else None
    if not ready:
        result["result"]["outcome"] = {"reason": "unavailable", "detail": detail}
        raise ValueError("harness not ready: " + detail)
    return probe.executable or ""


def run_attempt(
    registry: Registry,
    directory: Path,
    request: Request,
    state: Session,
    sink: ActivitySink,
    brief: str,
    pending: list[BaseException] | None = None,
    held: Path | None = None,
) -> Session:
    env = policy_blocks.launch_env(
        worker_env(request.cwd),
        registry.file(directory, "policy-blocks.jsonl"),
        state["liveness"]["attempt_id"],
    )
    harness = harnesses.ADAPTERS[request.harness].make(env, registry.safe(Path(request.harness_root)))
    errors: list[str] = []
    hooks = agent.RunHooks(unattended=False)
    result = Session(
        identity={"route": request.route, "assignment": request.assignment, "session_id": directory.name},
        usage={},
        liveness={**state["liveness"], "state": "failed"},
        launch=state["launch"].copy(),
        result={"problems": [], "transcript": {"path": None, "unavailable": "run did not finish"}},
    )

    def started(worker: Worker) -> None:
        registry.register_worker(directory, asdict(worker), harness.evidence.ref)

    def ref(value: str) -> None:
        try:
            registry.update(directory, result={"vendor_ref": value})
        except Exception as exc:
            errors.append(f"ref: {exc}")

    hooks.started, hooks.ref = started, ref
    guard = policy.Filter(read_only=not request.write, after_fact=harness.observation_only)

    dispatched = False

    def execute() -> agent.RunOutcome:
        nonlocal dispatched
        exe = request.exe or resolve_exe(request, env, result)
        spec = launch_spec(harness, request, state, env, exe, brief)
        if held:
            spec.argv[:0] = [sys.executable, "-I", str(Path(__file__).with_name("hold.py")), str(held)]
        launch_env = dict(spec.env)
        env.clear()
        env.update(launch_env)
        dispatched = True
        return agent.run(harness, spec, request.timeout, hooks, live=sink, policy=guard)

    def project(final: agent.AttemptResult) -> None:
        unavailable = result["result"].get("outcome")
        step = str((state["result"].get("outcome") or {}).get("evidence", {}).get("transition") or "")
        projected = attempt_result(final, guard, result["result"].get("harness_version", ""), request.harness, request.lane_name, step)
        result["liveness"].update(projected["liveness"])
        result["result"].update(projected["result"])
        result["usage"].update(projected["usage"])
        if unavailable and unavailable.get("reason") == "unavailable" and result["liveness"]["state"] == "failed":
            result["result"]["outcome"] = unavailable
        result["result"].update(
            stops=[cast(StopReport, asdict(report)) for report in hooks.stops],
            persistence_errors=errors,
            activity_capped=sink.capped,
            policy_findings=guard.findings,
            problems=result["result"]["problems"] + evidence.policy_problems(guard.findings),
        )
        result["liveness"]["ended_at"] = time.time()

    def persist(final: agent.AttemptResult) -> None:
        project(final)
        if not dispatched:
            result["liveness"].pop("admitted_at", None)
            result["liveness"]["reserved_usd"] = 0
        ledger.settle(registry, directory, result)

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
        result["result"]["persistence_errors"].extend(f"persist: {p.error}" for p in final.problems if p.stage == "persist")
        if not landed:
            result["liveness"]["state"] = "unknown"
    elif final is None and not attempt_landed(registry, directory, result):
        result["liveness"]["state"] = "unknown"


def attempt_landed(registry: Registry, directory: Path, result: Session) -> bool:
    """An uncertain write is evidence to reconcile, never permission to replay it."""
    try:
        return registry.read(directory, "attempt-" + result["liveness"]["attempt_id"] + ".json") == result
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
    finally:
        policy.sweep(env["DELEGATE_POLICY_ATTEMPT"])


def handoff(result: Session) -> str:
    """What the next fallback attempt is told: earlier work may exist, and why the previous candidate was unavailable."""
    text = "\nPrevious unavailable or quota-limited attempt may have changed files; inspect existing work before continuing.\n"
    outcome = result["result"].get("outcome")
    if outcome and outcome.get("reason") == "unavailable":
        text += redact(outcome.get("detail", ""))[:300] + "\n"
    return text


def refused(error: str) -> Session:
    """The result of a session that never got a slot: stopped, or failed with the admission error."""
    return Session(
        identity={},
        launch={},
        usage={},
        liveness={"state": "failed" if error else "stopped"},
        result={"stops": [], "persistence_errors": [], "problems": [error] if error else []},
    )


def _claim_execution(registry: Registry, directory: Path) -> Session | None:
    if directory != registry.path(directory.name):
        raise ValueError("session outside parent scope")
    with _MUTEX, registry.lock(directory):
        state: Session = registry.read(directory, "state.json")
        if state["liveness"]["state"] != "launching" or state["liveness"].get("stop_requested"):
            return
        state["liveness"]["supervisor"] = identity(os.getpid())
        registry.put(directory, "state.json", state)
    return state


def execute(directory: Path) -> None:
    registry = Registry()
    state = _claim_execution(registry, directory)
    if state is None:
        return
    request = registry.request(directory)
    before = git.snapshot(request.cwd, files=not request.write)
    receipt = verification.freeze(request) if request.role == "build" else None
    brief = registry.safe(Path(request.brief)).read_text()
    sink = ActivitySink(registry, directory, state["liveness"]["attempt_id"], request.activity_cap)
    attempts: list[Session] = []
    result: Session
    pending: list[BaseException] = []
    with closing(limits.Slots(registry, directory)) as slots:
        while True:
            if not slots.acquire(request):
                result = refused(slots.error)
                break
            request = slots.request or request
            state = registry.read(directory, "state.json")
            if not request.harness_root:
                request = replace(
                    request,
                    harness_root=str(directory / (harnesses.ADAPTERS[request.harness].root_prefix + state["liveness"]["attempt_id"])),
                )
                registry.put(directory, "request.json", asdict(request))
            result = run_attempt(registry, directory, request, state, sink, brief, pending, slots.held)
            attempts.append(result)
            with _MUTEX, registry.lock(directory):
                current = registry.read(directory, "state.json")
                unsafe = result["liveness"]["state"] == "unknown" or any(r["survivors"] or r["error"] for r in result["result"]["stops"])
                if current["liveness"].get("stop_requested"):
                    result["liveness"]["state"] = "unknown" if unsafe else "stopped"
                    break
                if unsafe:
                    result["liveness"]["state"] = "unknown"
                    break
                if pending or result["liveness"]["state"] == "unknown":
                    break
                try:
                    selected = routes.retry(registry, request, result)
                except ValueError as exc:
                    result = updated(result, result={"problems": result["result"]["problems"] + [str(exc)]})
                    break
                if selected is None:
                    break
                request = selected
                state = registry.advance(directory, request, current)
            sink.timeline = Timeline(scope=state["liveness"]["attempt_id"] + ":", output_cap=1500)
            sink.final_text = ""
            brief += handoff(result)
    publish(registry, directory, request, before, sink, attempts, result, receipt)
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
    receipt: Verification | None,
) -> None:
    after = git.snapshot(request.cwd, files=not request.write)
    git_violation = git.refs_changed(before, after)
    policy_findings = [finding for attempt in attempts for finding in attempt["result"].get("policy_findings", [])]
    problems = list(
        dict.fromkeys(
            p
            for attempt in [*attempts, result]
            for p in attempt["result"].get("problems", [])
            if p not in evidence.policy_problems(attempt["result"].get("policy_findings", []))
        )
    )
    blocks = policy_blocks.read(registry.file(directory, "policy-blocks.jsonl"))
    diagnostics, counts = evidence.command_diagnostics(registry.activity(directory.name), policy_findings, blocks)
    problems += [p for p in diagnostics if p not in problems]
    if not request.write:
        problems = git.change_problems(before, after) + problems
    result = updated(
        result,
        identity={"session_id": directory.name, "parent_id": registry.parent},
        usage={"accounting": result["usage"].get("accounting", {}) | {"commands": counts["total"], "commands_failed": counts["failed"]}},
        result={
            "attempts": attempts,
            "git_before": before,
            "git_after": after,
            "git_violation": git_violation,
            "persistence_errors": result["result"]["persistence_errors"] + sink.errors,
            "policy_findings": list(dict.fromkeys(policy_findings)),
            "problems": problems,
        },
    )
    if receipt:
        result["result"]["verification"] = verification.complete(receipt, result, request, registry, directory)
    registry.finish(directory, result)
    notify(registry.status(directory.name))


def notify(row: Session) -> None:
    """Best effort desktop notice; a failure never changes the session."""
    if sys.platform != "darwin" or os.environ.get("DELEGATE_NOTIFY") == "0":
        return
    text = f"{row['liveness']['state']} · {owner_label(row)}".replace("\\", "").replace('"', "'")
    title = (row["identity"].get("title") or row["identity"]["session_id"][:8]).replace("\\", "").replace('"', "'")
    try:
        script = f'display notification "{text}" with title "Delegate: {title}"'
        invoke(subprocess.run, ["osascript", "-e", script], env=lanes.stripped(os.environ), capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def stop(session: str) -> Stopped:
    registry, directory = Registry().locate(session)
    with _MUTEX, registry.lock(directory):
        state = registry.read(directory, "state.json")
        state["liveness"].update(stop_requested=True, updated_at=time.time())
        registry.put(directory, "state.json", state)
    cooperative = state["liveness"].get("phase") == "verifying" and observation(state["liveness"].get("supervisor")) == "matching"
    if cooperative or (state["liveness"]["state"] == "launching" and state["liveness"].get("reason")):
        return verification.cancelled_tree(registry, directory)
    reports: list[StoppedProcess] = []
    survivors: set[int] = set(state["liveness"].get("verifier_survivors", []))
    keys: tuple[Literal["supervisor", "worker", "verifier"], ...] = ("supervisor", "worker", "verifier")
    for key in keys:
        # Re-read: registration may have committed immediately before stop acquired the lock.
        current = registry.read(directory, "state.json")
        raw = cast("ProcessIdentity | None", current["liveness"].get(key))
        if not raw:
            continue
        owned = OwnedProcess(raw["pid"], raw["pgid"], raw["start"], raw["boot"])
        seen = observe_owned(owned)
        left = stop_pid(owned.pid, owned.start) if seen.kind == "matching" else ()
        survivors.update(left)
        reports.append({"kind": key, "identity": raw, "observation": seen.kind, "survivors": list(left)})
    unknown = any(r["observation"] == "unknown" for r in reports) or bool(state["liveness"].get("verifier_survivors"))
    report: Stopped = {"processes": reports, "survivors": sorted(survivors), "uncertain": unknown}
    registry.update(directory, liveness={"stop_report": report})
    return report


if __name__ == "__main__":
    execute(Path(sys.argv[1]).absolute())
