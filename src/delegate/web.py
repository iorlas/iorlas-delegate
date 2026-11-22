"""One capability-protected loopback listener, owned by the stdio server."""

import http.server
import json
import secrets
import threading

from . import panel, worker


class Loopback(http.server.ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def server_bind(self):
        # HTTPServer's reverse-DNS lookup can stall on macOS.
        super(http.server.HTTPServer, self).server_bind()
        self.server_name, self.server_port = self.server_address


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 2

    def reply(self, code, value, mime="application/json"):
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
            self.headers.get("Host") == self.server.owner.origin.removeprefix("http://")
            and self.headers.get("Origin", self.server.owner.origin) == self.server.owner.origin
        )

    def do_GET(self):
        if not self.allowed():
            self.reply(403, {"error": "origin or host denied"})
            return
        try:
            if self.path in (self.server.prefix, self.server.prefix + "/"):
                self.reply(
                    200,
                    panel.page(
                        panel.snapshot(self.server.owner.registry, url=self.server.owner.url, bounded=False), self.server.owner.url, True
                    ),
                    "text/html; charset=utf-8",
                )
            elif self.path == self.server.prefix + "/api/sessions":
                self.reply(200, {"html": panel.snapshot(self.server.owner.registry, url=self.server.owner.url, bounded=False)})
            else:
                self.reply(404, {"error": "not found"})
        except (OSError, ValueError, RuntimeError) as exc:
            self.reply(500, {"error": str(exc)})

    def do_POST(self):
        if self.path != self.server.prefix + "/api/stop":
            self.reply(404, {"error": "not found"})
            return
        if not self.allowed() or self.headers.get("Origin") != self.server.owner.origin:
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

    def log_message(self, *_):
        pass


class Manage:
    def __init__(self, registry):
        self.registry = registry
        self.httpd = None
        self.thread = None
        self.url = ""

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
            self.thread.join(timeout=3)
            self.httpd = None
