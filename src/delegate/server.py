#!/usr/bin/env python3
"""Newline-delimited stdio MCP. stdout is exclusively JSON-RPC frames."""

from __future__ import annotations

import json
import os
import signal
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

# Direct script registration works without PYTHONPATH or an installed package.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from delegate import harnesses, panel, routing, ui, worker
from delegate.registry import _MUTEX, Record, Records, Registry, Request
from delegate.web import Manage

PROPERTIES = {
    "run": {
        "brief": {"type": "string", "minLength": 1},
        "harness": {"type": "string", "enum": list(harnesses.NAMES)},
        "model": {"type": "string"},
        "effort": {"type": "string"},
        "role": {"type": "string", "enum": list(routing.MODELS)},
        "cwd": {"type": "string"},
        "title": {"type": "string"},
    },
    "sessions": {"scope": {"type": "string", "enum": ["this", "all"], "default": "this"}},
    "stop": {"session": {"type": "string"}},
    "resume": {"session": {"type": "string"}, "brief": {"type": "string", "minLength": 1}},
}
REQUIRED: dict[str, list[str]] = {"run": ["brief"], "sessions": [], "stop": ["session"], "resume": ["session"]}
DESCRIPTIONS = {
    "run": "Start a detached delegate by role, or explicit harness/model/effort. Empty model uses the native default.",
    "sessions": "Snapshot delegate sessions; scope this parent (default) or all machine sessions.",
    "stop": "Request identity-validated stop of a delegate from any parent.",
    "resume": "Resume an inactive delegate vendor session as a new run, optionally with a new brief.",
}


def run_request(args: Record, cwd: str) -> Request:
    explicit = {"harness", "model", "effort"}
    request = Request("", "", "", cwd, "", title=args.get("title", ""))
    if "role" in args:
        if explicit & set(args):
            raise ValueError("use role OR explicit harness/model/effort")
        names = routing.select(args["role"])
        return replace(routing.apply(replace(request, role=args["role"]), names[0]), fallback=names[1:])
    if not explicit <= set(args) or args["harness"] not in harnesses.NAMES:
        raise ValueError("provide a role or explicit harness/model/effort")
    return replace(request, harness=args["harness"], model=args["model"], effort=args["effort"], write=True)


def validate(name: Any, args: Any) -> None:
    if not isinstance(name, str) or name not in PROPERTIES or not isinstance(args, dict):
        raise ValueError("unknown tool or invalid arguments")
    if set(args) - set(PROPERTIES[name]) or set(REQUIRED[name]) - set(args):
        raise ValueError("unexpected or missing arguments")
    if any(not isinstance(v, str) or (not v.strip() and not (v == "" and k in ("model", "effort"))) for k, v in args.items()):
        raise ValueError("arguments must be nonempty strings (model/effort may be empty)")
    if any(len(v) > (32000 if k == "brief" else 1000) for k, v in args.items()):
        raise ValueError("argument too long")


def describe(row: Record) -> str:
    transcript = row["transcript"].get("path") or row["transcript"].get("unavailable")
    return (
        f"{row['session_id']} {row['state']} {row['harness']}/{row['model']}. "
        f"Parent: {row['parent_id']}. Transcript: {transcript}. Activity: {row['session_dir']}/activity.jsonl"
    )


class Server:
    def __init__(self, first_activity_wait: float = 20.0) -> None:
        self.first_activity_wait = first_activity_wait
        self.registry = Registry()
        self.web = Manage(self.registry)
        self.fragment = ""

    def launch(self, request: Request, text: str) -> str:
        self.registry.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8", dir=self.registry.root) as brief:
            brief.write(text)
            brief.flush()
            return worker.spawn(replace(request, brief=brief.name))

    def resume(self, args: Record) -> str:
        scoped, directory = self.registry.locate(args["session"])
        row = scoped.status(directory.name)
        if row["state"] not in {"interrupted", "done", "failed", "stopped"}:
            raise ValueError("session still active or identity unknown; inspect or stop first")
        if not row.get("vendor_ref"):
            raise ValueError("no vendor session reference available for resume")
        request = Request(**scoped.read(directory, "request.json"))
        brief = args.get("brief")
        if brief is None:
            brief = scoped.safe(Path(request.brief)).read_text()
        with _MUTEX, scoped.lock(directory):
            current = scoped.read(directory, "state.json")
            if current.get("resumed_by"):
                previous, path = self.registry.locate(current["resumed_by"])
                if previous.status(path.name)["state"] not in {"done", "failed", "stopped", "interrupted"}:
                    raise ValueError("a previous resume is still active or unknown")
            selected = self.launch(replace(request, resume=row["vendor_ref"], role="", fallback=()), brief)
            current["resumed_by"] = selected
            scoped.put(directory, "state.json", current)
        return selected

    def await_first_activity(self, session: str) -> None:
        """The panel is a static snapshot, so give a new worker time to write its first line before painting."""
        deadline = time.monotonic() + self.first_activity_wait
        while time.monotonic() < deadline:
            row = next((r for r in self.registry.list_all() if r["session_id"] == session), None)
            if row is None or row["state"] in {"done", "failed", "stopped", "interrupted"}:
                return
            path = Path(row["session_dir"]) / "activity.jsonl"
            if path.exists() and path.stat().st_size:
                return
            time.sleep(0.25)

    def perform(self, name: str, args: Record) -> tuple[str | None, str]:
        if name == "run":
            cwd = str(Path(args.get("cwd", os.getcwd())).resolve())
            if not Path(cwd).is_dir():
                raise ValueError("cwd must be a directory")
            selected = self.launch(run_request(args, cwd), args["brief"])
            self.await_first_activity(selected)
            return selected, "Started"
        if name == "resume":
            selected = self.resume(args)
            self.await_first_activity(selected)
            return selected, "Resumed"
        if name == "stop":
            report = worker.stop(args["session"])
            return args["session"], f"Stop requested; survivors={report['survivors']}; uncertain={report['uncertain']}"
        if args.get("scope", "this") not in ("this", "all"):
            raise ValueError("scope must be this or all")
        rows = self.registry.list_all() if args.get("scope") == "all" else self.registry.list()
        return None, ("Sessions: " + "; ".join(describe(row) for row in rows))[:3000] if rows else "No sessions"

    def call(self, name: Any, args: Any) -> Record:
        selected, error = None, False
        scope = args.get("scope") if isinstance(args, dict) else None
        try:
            validate(name, args)
            self.web.start()
            selected, message = self.perform(name, args)
            row = next((r for r in self.registry.list_all() if r["session_id"] == selected), None)
            if row:
                message += " " + describe(row)
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            error, message = True, "Delegate failed: " + str(exc)
        try:
            self.fragment = panel.snapshot(self.registry, selected, self.web.url)
            rows = self.registry.list_all()
        except (OSError, ValueError, RuntimeError) as exc:
            self.fragment = "<p>Snapshot unavailable. Ask the agent to inspect delegate sessions.</p>"
            rows: Records = []
            print(f"snapshot: {exc}", file=sys.stderr)
        files = [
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
        text = f"Parent: {self.registry.parent}. " + " ".join(message.split())[:3500] + ". Live view: " + self.web.url
        return {
            "content": [{"type": "text", "text": text}],
            "isError": error,
            "_meta": {
                panel.META: self.fragment,
                "delegate/files": files,
                "delegate/url": self.web.url,
                "delegate/parent": self.registry.parent,
            },
        }

    def handle(self, message: Record) -> Record:
        method, params = message.get("method"), message.get("params", {})
        if method == "initialize":
            return {
                "protocolVersion": params.get("protocolVersion", "2025-11-25"),
                "capabilities": {"tools": {}, "resources": {}, "extensions": {"io.modelcontextprotocol/ui": {"mimeTypes": [ui.MIME]}}},
                "serverInfo": {"name": "delegate", "version": "0.1.0"},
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
                            **({"oneOf": [{"required": ["role"]}, {"required": ["harness", "model", "effort"]}]} if name == "run" else {}),
                        },
                        "_meta": {"ui": {"resourceUri": panel.URI, "visibility": ["model", "app"]}},
                    }
                    for name, props in PROPERTIES.items()
                ]
            }
        if method == "tools/call":
            return self.call(params.get("name"), params.get("arguments", {}))
        if method == "resources/list":
            return {"resources": [{"uri": panel.URI, "name": "Delegate snapshot", "mimeType": ui.MIME}]}
        if method == "resources/read":
            if params.get("uri") != panel.URI:
                raise ValueError("unknown resource")
            return {
                "contents": [
                    {
                        "uri": panel.URI,
                        "mimeType": ui.MIME,
                        "text": panel.page(self.fragment, self.web.url),
                        "_meta": {"ui": {"csp": {"connectDomains": [], "resourceDomains": [], "frameDomains": []}}},
                    }
                ]
            }
        if method in ("ping", "shutdown"):
            return {}
        raise LookupError("method not found")


def main() -> None:
    server = Server()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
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
    finally:
        server.web.close()


if __name__ == "__main__":
    main()
