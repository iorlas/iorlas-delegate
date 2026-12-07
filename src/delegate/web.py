"""One capability-protected loopback listener, owned by the stdio server."""

from __future__ import annotations

import http.server
import json
import secrets
import threading
from typing import Any, override

from . import panel, worker
from .registry import Registry


class Loopback(http.server.ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    owner: Manage
    prefix: str

    @override
    def server_bind(self) -> None:
        # HTTPServer's reverse-DNS lookup can stall on macOS.
        super(http.server.HTTPServer, self).server_bind()
        host, port, *_ = self.server_address
        self.server_name, self.server_port = str(host), port


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 2
    @property
    def loopback(self) -> Loopback:
        if not isinstance(self.server, Loopback):
            raise TypeError("handler outside Loopback")
        return self.server

    def reply(self, code: int, value: Any, mime: str = "application/json") -> None:
        body = (json.dumps(value) if mime == "application/json" else value).encode()
        self.send_response(code)
        for key, val in {
            "Content-Type": mime,
            "Content-Length": str(len(body)),
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"
            ),
        }.items():
            self.send_header(key, val)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        # Reject DNS rebinding as well as cross-origin browser API reads.
        return (
            self.headers.get("Host") == self.loopback.owner.origin.removeprefix("http://")
            and self.headers.get("Origin", self.loopback.owner.origin) == self.loopback.owner.origin
        )

    def do_GET(self):
        if not self.allowed():
            self.reply(403, {"error": "origin or host denied"})
            return
        try:
            owner = self.loopback.owner
            if self.path in (self.loopback.prefix, self.loopback.prefix + "/"):
                self.reply(
                    200,
                    panel.page(panel.snapshot(owner.registry, url=owner.url, bounded=False), owner.url, True),
                    "text/html; charset=utf-8",
                )
            elif self.path == self.loopback.prefix + "/api/sessions":
                self.reply(200, {"html": panel.snapshot(self.loopback.owner.registry, url=self.loopback.owner.url, bounded=False)})
            else:
                self.reply(404, {"error": "not found"})
        except (OSError, ValueError, RuntimeError) as exc:
            self.reply(500, {"error": str(exc)})

    def do_POST(self):
        if self.path != self.loopback.prefix + "/api/stop":
            self.reply(404, {"error": "not found"})
            return
        if not self.allowed() or self.headers.get("Origin") != self.loopback.owner.origin:
            self.reply(403, {"error": "origin denied"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("invalid body size")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or set(body) != {"session"} or not isinstance(body["session"], str):
                raise ValueError("expected session id")
            self.reply(200, worker.stop(body["session"]))
        except (OSError, ValueError, RuntimeError) as exc:
            self.reply(400, {"error": str(exc)})

    @override
    def log_message(self, format: str, *args: Any) -> None:
        pass


class Manage:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self.httpd: Loopback | None = None
        self.thread: threading.Thread | None = None
        self.url = ""
        self.origin = ""

    def start(self):
        if self.httpd:
            return self.url
        prefix = "/" + secrets.token_urlsafe(32)

        self.httpd = Loopback(("127.0.0.1", 0), Handler)
        self.httpd.owner, self.httpd.prefix = self, prefix
        self.origin = f"http://127.0.0.1:{self.httpd.server_port}"
        self.url = self.origin + prefix
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        return self.url

    def close(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            if self.thread:
                self.thread.join(timeout=3)
            self.httpd = None
