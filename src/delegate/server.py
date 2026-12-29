#!/usr/bin/env python3
"""Newline-delimited stdio MCP. stdout is exclusively JSON-RPC frames."""

from __future__ import annotations

import json
import os
import runpy
import tempfile
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

# Direct script registration works without PYTHONPATH or an installed package.
if __package__ in (None, ""):
    runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from any_agent.version import HarnessVersion, harness_version

from delegate import harnesses, projects, routes, routing, upgrade, verification, worker
from delegate.console import activity_summary, stamp
from delegate.evidence import result_text, tokens_text, verification_text
from delegate.records import FileInfo, Reply, ToolResult, updated, wire_session
from delegate.registry import _MUTEX, ANSWER, BRIEF_REFERENCE, TERMINAL, Record, Registry, Request, Session, observation, owner_label
from delegate.stdio import TASKS, VERSIONS, MissingCapability, UnsupportedVersion, serve
from delegate.stuck import is_stuck
from delegate.task_status import recent, resumable, sessions_text, task_message
from delegate.web import Manage

# The wire schema is also the CLI's parameter source; each name selects its Server handler.
VERBS: dict[str, tuple[list[str], dict[str, dict[str, str | int | list[str]]], str]] = {
    "run": (
        [],
        {
            "brief": {"type": "string"},
            "role": {"type": "string", "enum": list(routing.ROLES)},
            "session": {"type": "string"},
            "model": {"type": "string"},
            "cwd": {"type": "string"},
            "title": {"type": "string"},
            "owner": {"type": "string"},
        },
        "scout=facts; think=analysis/plan/review; text only. build=write even reports. "
        "Fresh: brief+role+cwd+owner; session=ID resumes it (brief optional; model refused). "
        "Only user-named model. Show Live view. No worker git mutations.",
    ),
    "list": (
        [],
        {"scope": {"type": "string", "enum": ["this", "all", "models"]}, "session": {"type": "string"}},
        "List scope=this/all/models, or inspect session. IDs accept unique prefixes (8+ chars).",
    ),
    "stop": (["session"], {"session": {"type": "string"}}, "Identity-validated stop from any parent."),
}


def run_request(args: dict[str, str], cwd: str) -> Request:
    request = Request("", "", "", cwd, "", title=args.get("title", ""), owner=args.get("owner", ""), role=args["role"])
    binding = projects.selection(cwd)
    if binding:
        name, lane = binding
        request = replace(request, harness=lane.harness, route=name, lane_name=lane.name, lane_kind=lane.kind, api_key_env=lane.env)
    selector = args.get("model", "").strip()
    if binding:
        return routes.choose(Registry(), replace(request, requested=selector))[0]
    candidates = routing.select(request.role, selector=selector, cwd=cwd)
    return replace(routing.apply(request, candidates[0]), fallback=candidates[1:], requested=selector)


def validate(name: object, args: object) -> tuple[str, dict[str, str]]:
    if not isinstance(name, str) or name not in VERBS or not isinstance(args, dict):
        raise ValueError("unknown tool or invalid arguments")
    required, properties, _ = VERBS[name]
    if set(args) - set(properties) or set(required) - set(args):
        raise ValueError("unexpected or missing arguments")
    if any(not isinstance(v, str) or not v.strip() for v in args.values()):
        raise ValueError("arguments must be nonempty strings")
    if any(len(v) > (32000 if k == "brief" else 1000) for k, v in args.items()):
        raise ValueError("argument too long")
    if name == "run":
        if "session" in args:
            if "model" in args:
                raise ValueError("model is refused with session; the saved model is pinned")
        elif "role" not in args or "brief" not in args:
            raise ValueError("fresh run requires role and brief; use session=ID to resume")
    return name, {key: str(value) for key, value in args.items()}


def models_text() -> str:
    """The catalog with readiness, for `list scope=models`: costs tokens only when asked."""
    env = dict(os.environ)
    effective, sandbox, _providers, _training, caps = routing.settings(env)
    lines: list[str] = []
    versions: dict[str, HarnessVersion] = {}
    for alias, (harness, model) in routing.CATALOG.items():
        adapter = harnesses.ADAPTERS[harness]
        _, explicit, advisory = adapter.models[alias]
        tier = (explicit + "; explicit only" if explicit in routing.TIERS else explicit) or (
            "/".join(name for name, aliases in effective.items() if alias in aliases) or "unavailable"
        )
        ok, why, probe = routing.ready_model((harness, model), env)
        kind = adapter.cli.kind
        versions.setdefault(kind, probe.harness_version or harness_version(kind, probe.version, None))
        status = ("ready; " + why if why else "ready") if ok else why or "not ready"
        if (cap := caps.resolve(harness, model)) is not None:
            status += f"; context={cap}"
        if advisory:
            status += "; " + advisory
        lines.append(f"{alias} = {harness}/{model or 'native'} ({tier}; {status})")
    lists = "; ".join(f"{name}=[{','.join(aliases)}]" for name, aliases in effective.items())
    modes = "; ".join(f"{name}: {mode}" for name, mode in sandbox.items())
    version_lines = [
        f"{kind}: installed {v.installed or 'unknown'}"
        + (f"; pinned {v.pinned}" if v.pinned else f"; latest {v.latest or 'unknown'}" + ("; behind" if v.behind else ""))
        + f"; upgrade: {v.upgrade}"
        for kind, v in versions.items()
    ]
    return (
        "Harnesses:\n"
        + "\n".join(version_lines)
        + "\nTiers: "
        + lists
        + ". Sandbox: "
        + modes
        + ". Models: "
        + "; ".join(lines)
        + ". Any other: harness:model-id."
    )


def describe(row: Session) -> str:
    row = updated(row, liveness={"state": "stuck" if is_stuck(row) else row["liveness"]["state"]})
    asked = f" (asked {row['launch']['requested']})" if row["launch"].get("requested") else ""
    model = row["result"].get("actual_model") or row["launch"]["model"]
    text = f"{row['identity']['session_id']} {row['liveness']['state']} {row['launch']['harness']}/{model}{asked} · {owner_label(row)}"
    text += " · " + row["liveness"]["reason"] if row["liveness"].get("reason") else ""
    text += " · verification scheduled" if row["identity"].get("role") == "build" and row["liveness"]["state"] not in TERMINAL else ""
    done = row["liveness"]["state"] in TERMINAL
    text += " · resumable" if resumable(row) else ""
    text += tokens_text(row["usage"].get("tokens", {}))
    text += f" · sandbox: {row['launch']['sandbox']}" if row["launch"].get("sandbox") else ""
    if verdict := verification_text(row) if done else "":
        text += "\n" + verdict
    if done and (closing := result_text(row)):
        text += " · " + closing
    text += f" · receipt: {row['identity']['session_dir']}/result.json" if done and row["identity"].get("role") == "build" else ""
    transcript = row["result"].get("transcript", {})
    return text + (f" · transcript: {transcript.get('path') or transcript.get('unavailable')}" if done else "")


class Server:
    def __init__(self) -> None:
        self.registry = Registry()
        self.web = Manage(self.registry)

    def launch(self, request: Request, text: str) -> str:
        self.registry.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8", dir=self.registry.root) as brief:
            brief.write(text)
            brief.flush()
            return worker.spawn(replace(request, brief=brief.name))

    def _resume(self, args: dict[str, str], rows: list[Session]) -> tuple[str, str]:
        scoped, directory = self.registry.locate(args["session"])
        row = next((r for r in rows if r["identity"]["session_id"] == directory.name), None)
        if row is None:
            raise ValueError("session absent from snapshot; retry")
        if row["liveness"]["state"] not in TERMINAL:
            raise ValueError("session still active or identity unknown; inspect or stop first")
        if not row["result"].get("vendor_ref"):
            raise ValueError("no vendor session reference available for resume")
        request = scoped.request(directory)
        projects.admit(replace(request, resume=row["result"]["vendor_ref"]), routing.settings()[3])
        brief = args.get("brief")
        if brief is not None:
            brief = f"{BRIEF_REFERENCE}{request.brief}\n" + brief
        if brief is None:
            brief = scoped.safe(Path(request.brief)).read_text()
        with _MUTEX, scoped.lock(directory):
            current = scoped.read(directory, "state.json")
            supervisor = current["liveness"].get("supervisor") or current["liveness"].get("launcher")
            if supervisor and observation(supervisor) not in ("gone", "different_process"):
                raise ValueError("supervisor still finalizing or identity unknown; wait before resume")
            if current["liveness"].get("verifier_survivors") or any(
                current["liveness"].get(k) and observation(current["liveness"][k]) not in ("gone", "different_process")
                for k in ("worker", "verifier")
            ):
                raise ValueError("worker still active or identity unknown; inspect or stop first")
            if current["liveness"].get("resumed_by"):
                previous = next((r for r in rows if r["identity"]["session_id"] == current["liveness"]["resumed_by"]), None)
                if previous is None or previous["liveness"]["state"] not in TERMINAL:
                    raise ValueError("a previous resume is still active or unknown")
            owner = request.owner if row["identity"]["parent_id"] == self.registry.parent else ""
            selected = self.launch(
                replace(request, owner=owner, resume=row["result"]["vendor_ref"], fallback=(), previous_session=directory.name), brief
            )
            current["liveness"]["resumed_by"] = selected
            scoped.put(directory, "state.json", current)
        return selected, "Resumed"

    def run(self, args: dict[str, str], rows: list[Session]) -> tuple[str, str]:
        if "session" in args:
            return self._resume(args, rows)
        cwd = str(Path(args.get("cwd", os.getcwd())).resolve())
        if not Path(cwd).is_dir():
            raise ValueError("cwd must be a directory")
        return self.launch(run_request(args, cwd), args["brief"]), "Started"

    def stop(self, args: dict[str, str], rows: list[Session]) -> tuple[str, str]:
        _, directory = self.registry.locate(args["session"])
        report = worker.stop(directory.name)
        message = f"Stop requested; survivors={report['survivors']}; uncertain={report['uncertain']}"
        if report["survivors"] or report["uncertain"]:
            raise RuntimeError(message)
        return directory.name, message

    def list(self, args: dict[str, str], rows: list[Session]) -> tuple[str | None, str]:
        if "session" in args:
            _, directory = self.registry.locate(args["session"])
            return directory.name, "Session"
        if args.get("scope", "this") not in ("this", "all", "models"):
            raise ValueError("scope must be this, all or models")
        if args.get("scope") == "models":
            return None, models_text()
        rows = [r for r in rows if args.get("scope") == "all" or r["identity"]["parent_id"] == self.registry.parent]
        return None, sessions_text(rows, args.get("scope") == "all", self.registry.corrupt)

    def call(self, name: object, args: object, *, machine: bool = False) -> ToolResult:
        selected, row, error = None, None, False
        scope = args.get("scope") if isinstance(args, dict) else None
        rows = self.registry.list_all()
        try:
            name, args = validate(name, args)
            selected, message = getattr(self, name)(args, rows)
            row = next((r for r in rows if r["identity"]["session_id"] == selected), None)
            if selected and row is None:
                scoped, directory = self.registry.locate(selected)
                row = scoped.status(directory.name)
                rows = [*rows, row]
            if row:
                row = verification.current(row)
                if name == "list" and row["liveness"]["state"] in TERMINAL:
                    scoped, directory = self.registry.locate(selected)
                    message += " " + self.terminal_text(scoped, directory, row)
                    scoped.acknowledge(directory)
                else:
                    message += " " + describe(row)
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            error, message = True, "Delegate failed: " + str(exc)
        if name == "list" and scope != "models" and selected is None:
            rows, _ = recent(
                [r for r in rows if scope == "all" or r["identity"]["parent_id"] == self.registry.parent],
                all_rows=scope == "all",
            )
        files: list[FileInfo] = [
            {
                "session": r["identity"]["session_id"],
                "parent_id": r["identity"]["parent_id"],
                "transcript": r["result"]["transcript"],
                "activity": r["identity"]["session_dir"] + "/activity.jsonl",
            }
            for r in rows
            if r["identity"]["session_id"] == selected
            or (selected is None and (scope == "all" or r["identity"]["parent_id"] == self.registry.parent))
        ]
        while len(json.dumps(files).encode()) > 12000:
            files.pop()
        unavailable = ""
        try:
            if not machine:
                self.web.start()
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            self.web.url = ""
            unavailable = " ".join(str(exc).split()) or type(exc).__name__
        link = self.web.url + ("#/session/" + selected if selected else "")
        message = "\n".join(" ".join(line.split()) for line in message.splitlines())
        view = ". Live view unavailable: " + unavailable if unavailable else ". Live view: " + link
        text = (message if name == "list" and scope != "models" else message[:3500]) + view
        if name == "run" and selected and not error:
            text += ". Call list for status."
        if machine and not error:
            text = json.dumps(wire_session(row) if selected and row else [wire_session(r) for r in rows] if scope != "models" else message)
        return {
            "content": [{"type": "text", "text": text}],
            "isError": error,
            "_meta": {"delegate/files": files, "delegate/url": self.web.url, "delegate/parent": self.registry.parent},
        }

    def task_directory(self, session: str) -> tuple[Registry, Path]:
        try:
            scoped, directory = self.registry.locate(session)
        except FileNotFoundError as exc:
            raise ValueError("unknown taskId") from exc
        if directory.name != session:
            raise ValueError("taskId must be a full session id")
        return scoped, directory

    def terminal_text(self, scoped: Registry, directory: Path, row: Session) -> str:
        lines = [describe(row)]
        if scoped.file(directory, "result.json").exists():
            answer = scoped.read(directory, "result.json")["result"].get("summary", {}).get("text") or ""
            if answer:
                lines.append(answer[:ANSWER] + (f"\n[cut at {ANSWER} characters]" if len(answer) > ANSWER else ""))
        path = row["result"]["transcript"].get("path")
        lines.append(f"full record: {path}" if path else f"no transcript: {row['result']['transcript'].get('unavailable')}")
        return "\n".join(lines)

    def task(self, session: str, *, creating: bool = False) -> Reply:
        scoped, directory = self.task_directory(session)
        row = verification.current(scoped.status(session))
        activity = scoped.file(directory, "activity.jsonl")
        summary = activity_summary(activity, stamp(activity))
        state = row["liveness"]["state"]
        status = {"done": "completed", "failed": "completed", "interrupted": "completed", "stopped": "cancelled"}.get(state, "working")
        task: Reply = {
            "resultType": "task" if creating else "complete",
            "taskId": session,
            "assignmentId": row["identity"].get("assignment", session),
            "status": status,
            "statusMessage": task_message(row, summary, time.time()),
            "createdAt": datetime.fromtimestamp(row["liveness"]["created_at"], UTC).isoformat(),
            "lastUpdatedAt": datetime.fromtimestamp(
                row["liveness"].get("ended_at") or max(row["liveness"]["updated_at"], summary.get("last_activity_at") or 0), UTC
            ).isoformat(),
            "ttlMs": None,
            "pollIntervalMs": 2000,
        }
        if state in TERMINAL and not creating:
            text = self.terminal_text(scoped, directory, row)
            task["result"] = {"resultType": "complete", "content": [{"type": "text", "text": text}], "isError": state != "done"}
            scoped.acknowledge(directory)
        return task

    def cancel(self, session: str) -> Reply:
        scoped, _ = self.task_directory(session)
        if scoped.status(session)["liveness"]["state"] not in TERMINAL:
            self.stop({"session": session}, [])
        return {"resultType": "complete"}

    def handle(self, message: Record) -> Reply:
        method, raw_params = message.get("method"), message.get("params", {})
        if not isinstance(raw_params, dict):
            raise ValueError("params must be an object")
        params: Record = raw_params
        meta = raw_params.get("_meta", {})
        if not isinstance(meta, dict):
            raise ValueError("_meta must be an object")
        requested = meta.get("io.modelcontextprotocol/protocolVersion")
        if requested is not None and requested not in VERSIONS:
            raise UnsupportedVersion(str(requested))
        info = {"name": "delegate", "version": ".".join(map(str, upgrade.version()))}
        if method in ("server/discover", "initialize"):
            return (
                {"protocolVersion": VERSIONS[-1], "capabilities": {"tools": {}}, "serverInfo": info}
                if method == "initialize"
                else {
                    "resultType": "complete",
                    "supportedVersions": VERSIONS,
                    "ttlMs": 0,
                    "cacheScope": "private",
                    "capabilities": {"tools": {}, "extensions": {TASKS: {}}},
                    "_meta": {"io.modelcontextprotocol/serverInfo": info},
                }
            )
        extensions = meta.get("io.modelcontextprotocol/clientCapabilities", {}).get("extensions", {})
        if method in ("tasks/get", "tasks/cancel"):
            if TASKS not in extensions:
                raise MissingCapability(TASKS)
            session = params.get("taskId")
            if not isinstance(session, str):
                raise ValueError("taskId must be a string")
            return self.task(session) if method == "tasks/get" else self.cancel(session)
        if method == "tools/list":
            return {
                "resultType": "complete",
                **({"ttlMs": 0, "cacheScope": "private"} if requested == VERSIONS[0] else {}),
                "tools": [
                    {
                        "name": name,
                        "description": description,
                        "inputSchema": {
                            "type": "object",
                            "properties": properties,
                            "additionalProperties": False,
                            **({"required": required} if required else {}),
                        },
                    }
                    for name, (required, properties, description) in VERBS.items()
                ],
            }
        if method == "tools/call":
            result = self.call(params.get("name"), params.get("arguments", {}))
            if params.get("name") == "run" and not result["isError"] and TASKS in extensions:
                return self.task(result["_meta"]["delegate/files"][0]["session"], creating=True)
            return {"resultType": "complete", "content": result["content"], "isError": result["isError"], "_meta": result["_meta"]}
        if method == "ping":
            return {"resultType": "complete"}
        raise LookupError("method not found")


def main() -> None:
    serve(Server())


if __name__ == "__main__":
    main()
