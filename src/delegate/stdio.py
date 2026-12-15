"""Concurrent JSONL transport; only the response lock owns stdout."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import sys
import time
from concurrent.futures import Future, wait
from dataclasses import dataclass, field
from queue import SimpleQueue
from threading import Lock, Thread
from typing import TYPE_CHECKING

from delegate.records import Record

if TYPE_CHECKING:
    from delegate.server import Server

VERSIONS = ["2026-07-28", "2025-11-25"]
TASKS = "io.modelcontextprotocol/tasks"


class UnsupportedVersion(ValueError):
    pass


class MissingCapability(ValueError):
    pass


# Launch probes have finite timeouts; EOF also bounds a broken handler.
DRAIN_SECONDS = 600
METHODS = {"initialize", "server/discover", "tools/list", "tools/call", "tasks/get", "tasks/cancel", "ping"}


@dataclass
class Request:
    message: Record
    started: float = field(default_factory=time.monotonic)
    done: Future[None] = field(default_factory=Future)


def response(server: Server, message: Record) -> Record:
    try:
        return {"result": server.handle(message)}
    except MissingCapability as exc:
        return {
            "error": {
                "code": -32021,
                "message": "Missing required client capability",
                "data": {"requiredCapabilities": {"extensions": {str(exc): {}}}},
            }
        }
    except UnsupportedVersion as exc:
        return {
            "error": {"code": -32022, "message": "Unsupported protocol version", "data": {"supported": VERSIONS, "requested": str(exc)}}
        }
    except (ValueError, TypeError, AttributeError) as exc:
        return {"error": {"code": -32602, "message": str(exc)}}
    except LookupError as exc:
        return {"error": {"code": -32601, "message": str(exc)}}
    except Exception:
        return {"error": {"code": -32603, "message": "internal error"}}


def trace(request: Request, reply: Record, salt: bytes) -> None:
    message = request.message
    params = message.get("params")
    meta = params.get("_meta") if isinstance(params, dict) else None
    meta = meta if isinstance(meta, dict) else {}
    caps = meta.get("io.modelcontextprotocol/clientCapabilities")
    extensions = caps.get("extensions") if isinstance(caps, dict) else None
    default = VERSIONS[0] if message.get("method") == "server/discover" else VERSIONS[-1]
    version = meta.get("io.modelcontextprotocol/protocolVersion", default)
    version = version if version in VERSIONS else "unsupported"
    method = message.get("method")
    method = method if method in METHODS else "unknown"
    ident = hashlib.blake2s(json.dumps(message.get("id")).encode(), key=salt, digest_size=6).hexdigest()
    result, error = reply.get("result"), reply.get("error")
    status = result.get("status", "complete") if isinstance(result, dict) else "error"
    status = status if status in {"working", "completed", "failed", "cancelled", "complete"} else "unknown"
    code = error.get("code") if isinstance(error, dict) else None
    elapsed = (time.monotonic() - request.started) * 1000
    print(
        f"delegate method={method} id={ident} elapsedMs={elapsed:.1f} protocol={version} "
        f"tasks={isinstance(extensions, dict) and TASKS in extensions} status={code or status}",
        file=sys.stderr,
        flush=True,
    )


def parse(line: str) -> Record:
    message = json.loads(line)
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        raise ValueError("invalid JSON-RPC request")
    return message


class Transport:
    def __init__(self, server: Server) -> None:
        self.server = server
        self.output = Lock()
        self.salt = os.urandom(16)
        self.tracing = os.environ.get("DELEGATE_TRACE") == "1"

    def finish(self, request: Request, reply: Record) -> None:
        with self.output:
            if request.done.done():
                return
            try:
                frame = json.dumps({"jsonrpc": "2.0", "id": request.message.get("id"), **reply})
            except (TypeError, ValueError):
                reply = {"error": {"code": -32603, "message": "internal error"}}
                frame = json.dumps({"jsonrpc": "2.0", "id": request.message.get("id"), **reply})
            print(frame, flush=True)
            if self.tracing:
                trace(request, reply, self.salt)
            request.done.set_result(None)

    def work(self, queue: SimpleQueue[Request | None]) -> None:
        while (request := queue.get()) is not None:
            if not request.done.done():
                self.finish(request, response(self.server, request.message))


def serve(server: Server) -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    transport = Transport(server)
    calls: SimpleQueue[Request | None] = SimpleQueue()
    cancels: SimpleQueue[Request | None] = SimpleQueue()
    pending: list[Request] = []
    for queue in [calls] * 8 + [cancels]:
        Thread(target=transport.work, args=(queue,), daemon=True).start()
    for line in sys.stdin:
        try:
            message = parse(line)
        except (json.JSONDecodeError, ValueError) as exc:
            code = -32700 if isinstance(exc, json.JSONDecodeError) else -32602
            transport.finish(Request({}), {"error": {"code": code, "message": str(exc)}})
            continue
        if "id" not in message:
            continue
        request = Request(message)
        if message["method"] in ("tools/call", "tasks/cancel"):
            pending = [item for item in pending if not item.done.done()]
            pending.append(request)
            (calls if message["method"] == "tools/call" else cancels).put(request)
        else:
            transport.finish(request, response(server, message))
    # Only normal EOF reaches the drain; signals and reader failures exit promptly.
    if pending:
        wait([item.done for item in pending], timeout=DRAIN_SECONDS)
        for item in pending:
            transport.finish(item, {"error": {"code": -32603, "message": "server shutdown timeout"}})
    for _ in range(8):
        calls.put(None)
    cancels.put(None)
