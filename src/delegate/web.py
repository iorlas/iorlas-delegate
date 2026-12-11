"""One shared, capability-protected loopback server for every session: lazily started, detached, same URL each time."""

from __future__ import annotations

import http.server
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, override

from atomic_io import atomic_write_json
from stream_proc import stop_pid

from . import panel, upgrade, worker
from .registry import Registry, identity

PORT = 47853
IDLE_SECONDS = 3600.0


class Loopback(http.server.ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    owner: Hub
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
        self.loopback.owner.touched = time.monotonic()
        if not self.allowed():
            self.reply(403, {"error": "origin or host denied"})
            return
        try:
            owner = self.loopback.owner
            if self.path in (self.loopback.prefix, self.loopback.prefix + "/"):
                self.reply(
                    200,
                    panel.page(panel.snapshot(owner.registry)),
                    "text/html; charset=utf-8",
                )
            elif self.path == self.loopback.prefix + "/api/sessions":
                self.reply(200, {"html": panel.snapshot(self.loopback.owner.registry)})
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


class Hub:
    """The listener itself; lives in the detached server process."""

    def __init__(self, registry: Registry, port: int = 0, token: str = "") -> None:
        self.registry = registry
        self.port = port
        self.token = token or secrets.token_urlsafe(32)
        self.httpd: Loopback | None = None
        self.thread: threading.Thread | None = None
        self.url = ""
        self.origin = ""
        self.touched = time.monotonic()

    def start(self):
        if self.httpd:
            return self.url
        prefix = "/" + self.token
        self.httpd = Loopback(("127.0.0.1", self.port), Handler)
        self.httpd.owner, self.httpd.prefix = self, prefix
        self.port = self.httpd.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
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


def state_file(registry: Registry) -> Path:
    return registry.root / "web.json"


def reachable(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/sessions", timeout=1) as reply:
            return reply.status == 200
    except (OSError, ValueError):
        return False


def saved(registry: Registry) -> dict[str, Any]:
    try:
        return json.loads(state_file(registry).read_text())
    except (OSError, ValueError):
        return {}


def saved_url(registry: Registry) -> str:
    record = saved(registry)
    return f"http://127.0.0.1:{record['port']}/{record['token']}" if "port" in record and "token" in record else ""


class Manage:
    """What an MCP server holds: finds the shared server, starting it detached when it is not running."""

    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self.url = ""

    def start(self) -> str:
        url = saved_url(self.registry)
        live = bool(url) and reachable(url)
        if live and tuple(saved(self.registry).get("version") or ()) < upgrade.version():
            who = saved(self.registry).get("identity")
            if who:
                stop_pid(who["pid"], who["start"])  # an older page server: replace it, keeping port and token
            live = False
        if not live:
            env = dict(os.environ, DELEGATE_DATA_DIR=str(self.registry.root), PYTHONPATH=str(Path(__file__).resolve().parents[1]))
            subprocess.Popen(
                [sys.executable, "-B", "-m", "delegate.web"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
                close_fds=True,
            )
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                url = saved_url(self.registry)
                if url and reachable(url):
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("live page server did not start (port busy?)")
        self.url = url
        return url


def serve() -> int:
    """Detached entry point: keep one fixed port and token; leave when idle and no worker is active."""
    os.umask(0o077)
    registry = Registry()
    try:
        token = json.loads(state_file(registry).read_text())["token"]
    except (OSError, ValueError, KeyError):
        token = ""
    hub = Hub(registry, int(os.environ.get("DELEGATE_WEB_PORT", PORT)), token)
    try:
        hub.start()
    except OSError:
        return 1  # the port is held: another live page server already owns it
    record = {"port": hub.port, "token": hub.token, "version": list(upgrade.version()), "identity": identity(os.getpid())}
    atomic_write_json(state_file(registry), record)
    while True:
        time.sleep(30)
        busy = any(row["state"] in panel.ACTIVE for row in registry.list_all())
        if not busy and time.monotonic() - hub.touched > IDLE_SECONDS:
            hub.close()
            return 0


if __name__ == "__main__":
    sys.exit(serve())
