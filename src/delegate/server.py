#!/usr/bin/env python3
"""Newline-delimited stdio MCP. stdout is exclusively JSON-RPC frames."""

from __future__ import annotations

import json
import os
import runpy
import signal
import sys
import tempfile
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

# Direct script registration works without PYTHONPATH or an installed package.
if __package__ in (None, ""):
    runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from any_agent.version import HarnessVersion, harness_version

from delegate import harnesses, routing, upgrade, verification, worker
from delegate.console import activity_summary, stamp
from delegate.evidence import compact, result_text, tokens_text, verification_text
from delegate.records import FileInfo, Reply, ToolResult
from delegate.registry import _MUTEX, ANSWER, TERMINAL, Record, Registry, Request, Session, observation, owner_label
from delegate.stuck import is_stuck
from delegate.task_status import task_message
from delegate.web import Manage

VERSIONS = ["2026-07-28", "2025-11-25"]
TASKS = "io.modelcontextprotocol/tasks"

# The wire schema is also the CLI's parameter source; each name selects its Server handler.
VERBS: dict[str, tuple[list[str], dict[str, dict[str, str | int | list[str]]], str]] = {
    "run": (
        ["brief", "role"],
        {
            "brief": {"type": "string", "minLength": 1},
            "role": {"type": "string", "enum": list(routing.ROLES)},
            "model": {"type": "string"},
            "cwd": {"type": "string"},
            "title": {"type": "string"},
            "owner": {"type": "string"},
        },
        "scout=find facts; think=analyze/plan/review; both return text only. build=write any file, even reports. "
        "Set model only if user-named. Pass cwd and owner. Show Live view. "
        "Workers must not run git mutations.",
    ),
    "sessions": (
        [],
        {"scope": {"type": "string", "enum": ["this", "all", "models"], "default": "this"}, "session": {"type": "string"}},
        "List scope=this/all/models, or inspect session. IDs accept unique prefixes (8+ chars).",
    ),
    "stop": (["session"], {"session": {"type": "string"}}, "Identity-validated stop from any parent."),
    "resume": (
        ["session"],
        {"session": {"type": "string"}, "brief": {"type": "string", "minLength": 1}},
        "Resume an inactive vendor session as a new run; optional brief.",
    ),
}


def run_request(args: dict[str, str], cwd: str) -> Request:
    request = Request("", "", "", cwd, "", title=args.get("title", ""), owner=args.get("owner", ""), role=args["role"])
    selector = args.get("model", "").strip()
    candidates = routing.select(request.role, selector=selector)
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
    return name, {key: str(value) for key, value in args.items()}


def models_text() -> str:
    """The catalog with readiness, for `sessions scope=models`: costs tokens only when asked."""
    env = dict(os.environ)
    effective, sandbox, _providers = routing.settings(env)
    lines: list[str] = []
    versions: dict[str, HarnessVersion] = {}
    for alias, (harness, model) in routing.CATALOG.items():
        adapter = harnesses.ADAPTERS[harness]
        _, explicit, advisory = adapter.models[alias]
        tier = (explicit + "; explicit only" if explicit in routing.TIERS else explicit) or (
            "/".join(name for name, aliases in effective.items() if alias in aliases) or "unavailable"
        )
        ok, why, probe = adapter.ready(model, env)
        kind = adapter.cli.kind
        versions.setdefault(kind, probe.harness_version or harness_version(kind, probe.version, None))
        status = ("ready; " + why if why else "ready") if ok else why or "not ready"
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
    row = row | {"state": "stuck" if is_stuck(row) else row["state"]}
    asked = f" (asked {row['requested']})" if row.get("requested") else ""
    model = row.get("actual_model") or row["model"]
    text = f"{row['session_id']} {row['state']} {row['harness']}/{model}{asked} · {owner_label(row)}"
    text += " · " + row["reason"] if row.get("reason") else ""
    text += " · verification scheduled" if row.get("role") == "build" and row["state"] not in TERMINAL else ""
    done = row["state"] in TERMINAL
    text += tokens_text(row.get("tokens", {}))
    text += f" · sandbox: {row['sandbox']}" if row.get("sandbox") else ""
    if verdict := verification_text(row) if done else "":
        text += "\n" + verdict
    if done and (closing := result_text(row)):
        text += " · " + closing
    text += f" · receipt: {row['session_dir']}/result.json" if done and row.get("role") == "build" else ""
    return text + (f" · transcript: {row['transcript'].get('path') or row['transcript'].get('unavailable')}" if done else "")


def recent(rows: list[Session], all_rows: bool = False) -> tuple[list[Session], int]:
    cutoff = time.time() - 7 * 86400
    ordered = sorted(rows, key=lambda r: r["created_at"], reverse=True)
    shown = ordered if all_rows else [r for r in ordered if r["created_at"] >= cutoff][:10]
    return shown, len(rows) - len(shown)


def session_line(row: Session) -> str:
    row = row | {"state": "stuck" if is_stuck(row) else row["state"]}
    model = row.get("actual_model") or row["model"] or "default"
    title = " ".join((row.get("title") or "untitled").split())[:80]
    tokens = row.get("tokens") or {}
    usage = f"{compact(tokens.get('in'))} in / {compact(tokens.get('out'))} out"
    outcome = row.get("outcome")
    reason = outcome.get("reason", "") if outcome else ""
    problem = reason or next(iter(row.get("problems") or []), "")
    problem = row.get("reason") or " ".join(problem.split())[:60]
    text = f"{row['session_id'][:8]} {row['state']} {model} · {title} · {usage}"
    text += f" · sandbox: {row['sandbox']}" if row.get("sandbox") else ""
    text += " · " + verification_text(row, short=True) if row.get("role") == "build" else ""
    return text + (" · " + problem if problem else "")


def sessions_text(rows: list[Session], all_rows: bool = False, corrupt: dict[str, str] | None = None) -> str:
    shown, older = recent(rows, all_rows)
    text = "Sessions:\n" + "\n".join(session_line(row) for row in shown) if shown else "No sessions"
    text += "".join(f"\ncorrupt: {session}: {reason}" for session, reason in (corrupt or {}).items())
    return text + (f"\n+{older} older; scope=all for more" if older else "")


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

    def resume(self, args: dict[str, str], rows: list[Session]) -> tuple[str, str]:
        scoped, directory = self.registry.locate(args["session"])
        row = next((r for r in rows if r["session_id"] == directory.name), None)
        if row is None:
            raise ValueError("session absent from snapshot; retry")
        if row["state"] not in TERMINAL:
            raise ValueError("session still active or identity unknown; inspect or stop first")
        if not row.get("vendor_ref"):
            raise ValueError("no vendor session reference available for resume")
        request = scoped.request(directory)
        brief = args.get("brief")
        if brief is not None:
            brief = f"Original brief: {request.brief}\n" + brief
        if brief is None:
            brief = scoped.safe(Path(request.brief)).read_text()
        with _MUTEX, scoped.lock(directory):
            current = scoped.read(directory, "state.json")
            supervisor = current.get("supervisor") or current.get("launcher")
            if supervisor and observation(supervisor) not in ("gone", "different_process"):
                raise ValueError("supervisor still finalizing or identity unknown; wait before resume")
            if current.get("verifier_survivors") or any(
                current.get(k) and observation(current[k]) not in ("gone", "different_process") for k in ("worker", "verifier")
            ):
                raise ValueError("worker still active or identity unknown; inspect or stop first")
            if current.get("resumed_by"):
                previous = next((r for r in rows if r["session_id"] == current["resumed_by"]), None)
                if previous is None or previous["state"] not in TERMINAL:
                    raise ValueError("a previous resume is still active or unknown")
            owner = request.owner if row["parent_id"] == self.registry.parent else ""
            selected = self.launch(
                replace(request, owner=owner, resume=row["vendor_ref"], fallback=(), previous_session=directory.name), brief
            )
            current["resumed_by"] = selected
            scoped.put(directory, "state.json", current)
        return selected, "Resumed"

    def run(self, args: dict[str, str], rows: list[Session]) -> tuple[str, str]:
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

    def sessions(self, args: dict[str, str], rows: list[Session]) -> tuple[str | None, str]:
        if "session" in args:
            _, directory = self.registry.locate(args["session"])
            return directory.name, "Session"
        if args.get("scope", "this") not in ("this", "all", "models"):
            raise ValueError("scope must be this, all or models")
        if args.get("scope") == "models":
            return None, models_text()
        rows = [r for r in rows if args.get("scope") == "all" or r["parent_id"] == self.registry.parent]
        return None, sessions_text(rows, args.get("scope") == "all", self.registry.corrupt)

    def call(self, name: object, args: object, *, machine: bool = False) -> ToolResult:
        selected, row, error = None, None, False
        scope = args.get("scope") if isinstance(args, dict) else None
        rows = self.registry.list_all()
        try:
            name, args = validate(name, args)
            selected, message = getattr(self, name)(args, rows)
            row = next((r for r in rows if r["session_id"] == selected), None)
            if selected and row is None:
                scoped, directory = self.registry.locate(selected)
                row = scoped.status(directory.name)
                rows = [*rows, row]
            if row:
                row = verification.current(row)
                message += " " + describe(row)
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            error, message = True, "Delegate failed: " + str(exc)
        if name == "sessions" and scope != "models" and selected is None:
            rows, _ = recent([r for r in rows if scope == "all" or r["parent_id"] == self.registry.parent], all_rows=scope == "all")
        files: list[FileInfo] = [
            {
                "session": r["session_id"],
                "parent_id": r["parent_id"],
                "transcript": r["transcript"],
                "activity": r["session_dir"] + "/activity.jsonl",
            }
            for r in rows
            if r["session_id"] == selected or (selected is None and (scope == "all" or r["parent_id"] == self.registry.parent))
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
        link = self.web.url + ("#" + selected if selected else "")
        message = "\n".join(" ".join(line.split()) for line in message.splitlines())
        view = ". Live view unavailable: " + unavailable if unavailable else ". Live view: " + link
        text = (message if name == "sessions" and scope != "models" else message[:3500]) + view
        if name in ("run", "resume") and selected and not error:
            text += ". Call sessions for status."
        if machine and not error:
            text = json.dumps(row if selected else rows if scope != "models" else message)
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

    def task(self, session: str, *, creating: bool = False) -> Reply:
        scoped, directory = self.task_directory(session)
        row = verification.current(scoped.status(session))
        activity = scoped.file(directory, "activity.jsonl")
        summary = activity_summary(activity, stamp(activity))
        state = row["state"]
        status = {"done": "completed", "failed": "failed", "interrupted": "failed", "stopped": "cancelled"}.get(state, "working")
        task: Reply = {
            "resultType": "task" if creating else "complete",
            "taskId": session,
            "assignmentId": row.get("assignment", session),
            "status": status,
            "statusMessage": task_message(row, summary, time.time()),
            "createdAt": datetime.fromtimestamp(row["created_at"], UTC).isoformat(),
            "lastUpdatedAt": datetime.fromtimestamp(
                row.get("ended_at") or max(row["updated_at"], summary.get("last_activity_at") or 0), UTC
            ).isoformat(),
            "ttlMs": None,
            "pollIntervalMs": 2000,
        }
        if state in TERMINAL and not creating:
            lines = [describe(row)]
            if scoped.file(directory, "result.json").exists():
                answer = scoped.read(directory, "result.json").get("summary", {}).get("text") or ""
                if answer:
                    lines.append(answer[:ANSWER] + (f"\n[cut at {ANSWER} characters]" if len(answer) > ANSWER else ""))
            path = row["transcript"].get("path")
            lines.append(f"full record: {path}" if path else f"no transcript: {row['transcript'].get('unavailable')}")
            text = "\n".join(lines)
            if status == "failed":
                task["error"] = {"code": -32603, "message": text}
            else:
                task["result"] = {"resultType": "complete", "content": [{"type": "text", "text": text}], "isError": status == "cancelled"}
        return task

    def cancel(self, session: str) -> Reply:
        scoped, _ = self.task_directory(session)
        if scoped.status(session)["state"] not in TERMINAL:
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
                    "capabilities": {"tools": {}, "extensions": {TASKS: {}}},
                    "_meta": {"io.modelcontextprotocol/serverInfo": info},
                }
            )
        if method in ("tasks/get", "tasks/cancel"):
            session = params.get("taskId")
            if not isinstance(session, str):
                raise ValueError("taskId must be a string")
            return self.task(session) if method == "tasks/get" else self.cancel(session)
        if method == "tools/list":
            return {
                "resultType": "complete",
                "tools": [
                    {
                        "name": name,
                        "description": description,
                        "inputSchema": {"type": "object", "properties": properties, "required": required, "additionalProperties": False},
                    }
                    for name, (required, properties, description) in VERBS.items()
                ],
            }
        if method == "tools/call":
            result = self.call(params.get("name"), params.get("arguments", {}))
            extensions = meta.get("io.modelcontextprotocol/clientCapabilities", {}).get("extensions", {})
            if params.get("name") in ("run", "resume") and not result["isError"] and TASKS in extensions:
                return self.task(result["_meta"]["delegate/files"][0]["session"], creating=True)
            return {"resultType": "complete", "content": result["content"], "isError": result["isError"], "_meta": result["_meta"]}
        if method == "ping":
            return {"resultType": "complete"}
        raise LookupError("method not found")


class UnsupportedVersion(ValueError):
    pass


def main() -> None:
    server = Server()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    for line in sys.stdin:
        ident = None
        try:
            message = json.loads(line)
            if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
                raise ValueError("invalid JSON-RPC request")
            if "id" not in message:
                continue
            ident = message["id"]
            result = server.handle(message)
            reply = {"result": result}
        except UnsupportedVersion as exc:
            reply = {
                "error": {
                    "code": -32022,
                    "message": "Unsupported protocol version",
                    "data": {
                        "supported": VERSIONS,
                        "requested": str(exc),
                    },
                }
            }
        except json.JSONDecodeError:
            reply = {"error": {"code": -32700, "message": "invalid JSON"}}
        except (ValueError, TypeError, AttributeError) as exc:
            reply = {"error": {"code": -32602, "message": str(exc)}}
        except LookupError as exc:
            reply = {"error": {"code": -32601, "message": str(exc)}}
        except Exception as exc:
            print(f"delegate server: {exc}", file=sys.stderr)
            reply = {"error": {"code": -32603, "message": "internal error"}}
        print(json.dumps({"jsonrpc": "2.0", "id": ident, **reply}), flush=True)


if __name__ == "__main__":
    main()
