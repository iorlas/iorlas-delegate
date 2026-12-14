#!/usr/bin/env python3
"""Newline-delimited stdio MCP. stdout is exclusively JSON-RPC frames."""

from __future__ import annotations

import importlib
import json
import os
import shlex
import signal
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

# Direct script registration works without PYTHONPATH or an installed package.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from any_agent.version import HarnessVersion, harness_version

from delegate import harnesses, routing, upgrade, verification, worker
from delegate.evidence import compact, problems_text, result_text, tokens_text, verification_text
from delegate.records import FileInfo, Reply, ToolResult
from delegate.registry import _MUTEX, TERMINAL, Record, Registry, Request, Session, observation, owner_label
from delegate.watch import is_stuck
from delegate.watch_state import warning
from delegate.web import Manage

PROPERTIES: dict[str, dict[str, dict[str, str | int | list[str]]]] = {
    "run": {
        "brief": {"type": "string", "minLength": 1},
        "role": {"type": "string", "enum": list(routing.ROLES)},
        "model": {"type": "string"},
        "cwd": {"type": "string"},
        "title": {"type": "string"},
        "owner": {"type": "string"},
    },
    "sessions": {"scope": {"type": "string", "enum": ["this", "all", "models"], "default": "this"}, "session": {"type": "string"}},
    "stop": {"session": {"type": "string"}},
    "resume": {"session": {"type": "string"}, "brief": {"type": "string", "minLength": 1}},
}
REQUIRED: dict[str, list[str]] = {"run": ["brief", "role"], "sessions": [], "stop": ["session"], "resume": ["session"]}
DESCRIPTIONS = {
    "run": (
        "scout=find facts; think=analyze/plan/review; both return text only. build=write any file, even reports. "
        "Set model only if user-named. Pass cwd and owner. Show Live view; run Notify in background for completion. "
        "Workers must not run git mutations."
    ),
    "sessions": "List scope=this/all/models, or inspect session. IDs accept unique prefixes (8+ chars).",
    "stop": "Identity-validated stop from any parent.",
    "resume": "Resume an inactive vendor session as a new run; optional brief.",
}


def run_request(args: dict[str, str], cwd: str) -> Request:
    request = Request("", "", "", cwd, "", title=args.get("title", ""), owner=args.get("owner", ""), role=args["role"])
    selector = args.get("model", "").strip()
    candidates = routing.select(request.role, selector=selector)
    return replace(routing.apply(request, candidates[0]), fallback=candidates[1:], requested=selector)


def validate(name: object, args: object) -> tuple[str, dict[str, str]]:
    if not isinstance(name, str) or name not in PROPERTIES or not isinstance(args, dict):
        raise ValueError("unknown tool or invalid arguments")
    if set(args) - set(PROPERTIES[name]) or set(REQUIRED[name]) - set(args):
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
        tier = (
            (routing.EXPLICIT_TIERS[alias] + "; explicit only")
            if alias in routing.EXPLICIT_TIERS
            else (
                "/".join(name for name, aliases in effective.items() if alias in aliases)
                or ("explicit only" if harness == "pi" else "unavailable")
            )
        )
        ok, why, probe = harnesses.ready(harness, model, env)
        kind = "opencode" if harness in harnesses.PROFILES else harness
        versions.setdefault(kind, probe.harness_version or harness_version(kind, probe.version, None))
        status = ("ready; " + why if why else "ready") if ok else why or "not ready"
        if alias == "qwen-open":
            status += "; uncensored: not for unattended or write roles"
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


def describe(row: Session, *, compact: bool = False) -> str:
    if compact:
        text = f"{row['session_id'][:8]} {row['state']} {row.get('title') or 'untitled'}"
        closing = problems_text(row)
        text += f" ({closing})" if closing else ""
        return text if len(text) <= 160 else text[:157] + "..."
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


def sessions_text(rows: list[Session], all_rows: bool = False) -> str:
    shown, older = recent(rows, all_rows)
    text = "Sessions:\n" + "\n".join(session_line(row) for row in shown) if shown else "No sessions"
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

    def resume(self, args: dict[str, str], rows: list[Session]) -> str:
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
            if supervisor and observation(supervisor) == "matching":
                raise ValueError("supervisor still finalizing; wait before resume")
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
        return selected

    def perform(self, name: str, args: dict[str, str], rows: list[Session]) -> tuple[str | None, str]:
        if name == "run":
            cwd = str(Path(args.get("cwd", os.getcwd())).resolve())
            if not Path(cwd).is_dir():
                raise ValueError("cwd must be a directory")
            selected = self.launch(run_request(args, cwd), args["brief"])
            return selected, "Started"
        if name == "resume":
            selected = self.resume(args, rows)
            return selected, "Resumed"
        if name == "stop":
            _, directory = self.registry.locate(args["session"])
            report = worker.stop(directory.name)
            return directory.name, f"Stop requested; survivors={report['survivors']}; uncertain={report['uncertain']}"
        if "session" in args:
            _, directory = self.registry.locate(args["session"])
            return directory.name, "Session"
        if args.get("scope", "this") not in ("this", "all", "models"):
            raise ValueError("scope must be this, all or models")
        if args.get("scope") == "models":
            return None, models_text()
        rows = [r for r in rows if args.get("scope") == "all" or r["parent_id"] == self.registry.parent]
        return None, sessions_text(rows, all_rows=args.get("scope") == "all")

    def finished(self, rows: list[Session], since: float) -> tuple[str, list[Session]]:
        unseen = self.registry.unreported(rows, since=since)
        shown = [row for row in unseen[:5] if self.registry.reported(row["session_id"])]
        if not shown:
            return "", unseen
        text = "; ".join(describe(row, compact=True) for row in shown)
        more = f" +{len(unseen) - 5} more" if len(unseen) > 5 else ""
        return f"Finished since you last looked: {text}{more}. Run `sessions` for details. ", unseen

    def call(self, name: object, args: object) -> ToolResult:
        selected, error = None, False
        scope = args.get("scope") if isinstance(args, dict) else None
        since = self.registry.since()
        rows = self.registry.list_all()
        prefix, _unseen = self.finished(rows, since)
        try:
            name, args = validate(name, args)
            selected, message = self.perform(name, args, rows)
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
        notice = warning(self.registry, rows) if name in ("run", "resume", "sessions") else ""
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
            self.web.start()
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            self.web.url = ""
            unavailable = " ".join(str(exc).split()) or type(exc).__name__
        link = self.web.url + ("#" + selected if selected else "")
        message = "\n".join(" ".join(line.split()) for line in message.splitlines())
        view = ". Live view unavailable: " + unavailable if unavailable else ". Live view: " + link
        text = prefix + (message if name == "sessions" and scope != "models" else message[:3500]) + view
        if upgrade.pending:
            text += ". Update ready: reconnect the delegate server to apply it."
        if name in ("run", "resume") and selected and not error:
            command = shlex.join([sys.executable, "-B", str(Path(__file__).resolve()), "wait", selected])
            text += (" Notify: " if upgrade.pending else ". Notify: ") + command
        if notice:
            text += "\n" + notice
        return {
            "content": [{"type": "text", "text": text}],
            "isError": error,
            "_meta": {
                "delegate/files": files,
                "delegate/url": self.web.url,
                "delegate/parent": self.registry.parent,
            },
        }

    def handle(self, message: Record) -> Reply:
        method, raw_params = message.get("method"), message.get("params", {})
        if not isinstance(raw_params, dict):
            raise ValueError("params must be an object")
        params: Record = raw_params
        if method == "initialize":
            return {
                "protocolVersion": params.get("protocolVersion", "2025-11-25"),
                "capabilities": {"tools": {"listChanged": True}},
                "serverInfo": {"name": "delegate", "version": ".".join(map(str, upgrade.version()))},
            }
        if method == "tools/list":
            return {
                "tools": [
                    {
                        "name": name,
                        "description": DESCRIPTIONS[name],
                        "inputSchema": {
                            "type": "object",
                            "properties": props,
                            "required": REQUIRED[name],
                            "additionalProperties": False,
                        },
                    }
                    for name, props in PROPERTIES.items()
                ]
            }
        if method == "tools/call":
            result = self.call(params.get("name"), params.get("arguments", {}))
            return {"content": result["content"], "isError": result["isError"], "_meta": result["_meta"]}
        if method in ("ping", "shutdown"):
            return {}
        raise LookupError("method not found")


def main() -> None:
    server = Server()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    for line in sys.stdin:
        ident = None
        try:
            fresh = importlib.import_module("delegate.upgrade").fresh(server)
            if fresh is not server:
                server = fresh
                print(json.dumps({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}), flush=True)
            message = json.loads(line)
            if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
                raise ValueError("invalid JSON-RPC request")
            if "id" not in message:
                continue
            ident = message["id"]
            result = server.handle(message)
            reply = {"result": result}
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
    if sys.argv[1:2] in (["wait"], ["watch"], ["watch-check"]):  # the notify command: same entry point, so no PYTHONPATH is needed
        from delegate.__main__ import main as cli

        sys.exit(cli(sys.argv[1:]))
    main()
