"""One shared, Host/Origin-protected loopback server for every session: lazily started, detached, same URL each time."""

from __future__ import annotations

import errno
import http.client
import http.server
import json
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import cast, override
from urllib.parse import parse_qs, unquote, urlsplit

from atomic_io import atomic_write_json
from process_lock import LockHeldError, ProcessLock
from stream_proc import OwnedProcess, observe_owned, stop_pid

from . import console, feed, machine_wire, machines, tunnels, upgrade, worker
from .lanes import stripped
from .process import invoke
from .records import ProcessIdentity, SavedWeb
from .registry import Registry, identity

PORT = 57391
IDLE_SECONDS = 3600.0
DIST = Path(__file__).resolve().parents[2] / "console" / "dist"


class Loopback(http.server.ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    owner: Hub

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

    def reply(self, code: int, value: object, mime: str = "application/json") -> None:
        body = value if isinstance(value, bytes) else (json.dumps(value) if mime == "application/json" else cast(str, value)).encode()
        self.send_response(code)
        for key, val in {
            "Content-Type": mime,
            "Content-Length": str(len(body)),
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                "img-src 'self' data:; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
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
            url = urlsplit(self.path)
            if url.path == "/api/ping":
                self.reply(200, {"root": str(owner.registry.root), "version": ".".join(map(str, upgrade.version())), "machines": 1})
            elif url.path == "/api/overview":
                self.reply(200, machines.merge(dict(owner.data.overview()), "overview"))
            elif url.path in {"/api/machine", "/api/tail"}:
                self.machine(url.path, parse_qs(url.query))
            elif url.path == "/api/history":
                self.history(parse_qs(url.query, keep_blank_values=True))
            elif url.path == "/api/spend":
                self.spending(parse_qs(url.query, keep_blank_values=True))
            elif url.path == "/api/session":
                self.session(parse_qs(url.query, keep_blank_values=True))
            elif url.path == "/" or url.path.startswith("/assets/"):
                self.static(url.path)
            else:
                self.reply(404, {"error": "not found"})
        except (OSError, ValueError, RuntimeError) as exc:
            self.reply(500, {"error": str(exc)})

    def spending(self, query: dict[str, list[str]]) -> None:
        days = query.get("days", ["30"])
        try:
            if len(days) != 1:
                raise ValueError("duplicate days")
            value = int(days[0])
        except ValueError:
            self.reply(400, {"error": "invalid days"})
        else:
            self.reply(200, self.loopback.owner.data.spend(value))

    def machine(self, path: str, query: dict[str, list[str]]) -> None:
        if path == "/api/machine":
            view = query.get("view", [""])[0]
            if view not in {"feed", "overview"}:
                raise ValueError("invalid machine view")
            payload = feed.snapshot(local=True) if view == "feed" else self.loopback.owner.data.overview(bounded=True)
            self.reply(200, machine_wire.export(dict(payload), view))
            return
        sid = query.get("id", [""])[0]
        if not re.fullmatch(r"[0-9a-f]{32}", sid):
            raise ValueError("expected local session id")
        self.reply(
            200,
            feed.tail(
                sid,
                int(query.get("n", ["20"])[0]),
                int(query["before"][0]) if query.get("before") else None,
                query.get("part", [""])[0],
                int(query.get("offset", ["0"])[0]),
            ),
        )

    def history(self, query: dict[str, list[str]]) -> None:
        offset = query.get("offset", ["0"])
        if len(offset) != 1 or not re.fullmatch(r"[0-9]{1,9}", offset[0]):
            self.reply(400, {"error": "invalid history offset"})
        else:
            self.reply(200, self.loopback.owner.data.history(int(offset[0])))

    def session(self, query: dict[str, list[str]]) -> None:
        session, after = query.get("id", [""]), query.get("after", ["0"])
        if len(session) != 1 or not re.fullmatch(machines.ID, session[0]):
            self.reply(400, {"error": "invalid session id"})
        elif len(after) != 1 or not re.fullmatch(r"[0-9]+", after[0]):
            self.reply(400, {"error": "invalid after offset"})
        else:
            try:
                offset = int(after[0])
            except ValueError:
                self.reply(400, {"error": "invalid after offset"})
                return
            try:
                remote = machines.detail(session[0].lower(), "/api/session", {"after": offset})
                self.reply(200, remote if remote is not None else self.loopback.owner.data.session(session[0].lower(), offset))
            except FileNotFoundError:
                self.reply(404, {"error": "unknown session"})

    def static(self, route: str) -> None:
        relative = "index.html" if route == "/" else unquote(route).lstrip("/")
        if "\x00" in relative:
            self.reply(404, {"error": "not found"})
            return
        path = (DIST / relative).resolve()
        if not path.is_relative_to(DIST.resolve()) or ".." in Path(relative).parts:
            self.reply(404, {"error": "not found"})
        elif not (DIST / "index.html").is_file():
            self.reply(503, "console not built", "text/plain; charset=utf-8")
        elif not path.is_file() or (route != "/" and not path.is_relative_to((DIST / "assets").resolve())):
            self.reply(404, {"error": "not found"})
        else:
            mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.reply(200, path.read_bytes(), mime)

    def do_POST(self):
        if self.path != "/api/stop":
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
            if "~" in body["session"]:
                raise ValueError("remote sessions are read-only")
            self.reply(200, worker.stop(body["session"]))
        except (OSError, ValueError, RuntimeError) as exc:
            self.reply(400, {"error": str(exc)})

    @override
    def log_message(self, format: str, *args: object) -> None:
        pass


class Hub:
    """The listener itself; lives in the detached server process."""

    def __init__(self, registry: Registry, port: int | None = None) -> None:
        self.registry = registry
        self.data = console.Data(registry)
        record = saved(registry)
        previous = record.get("port")
        preferred = int(os.environ.get("DELEGATE_WEB_PORT", machines.port() or previous or PORT))
        self.fixed = bool(machines.port() or int(os.environ.get("DELEGATE_WEB_PORT", "0")))
        if not self.fixed and preferred == record.get("moved_from"):
            preferred = previous or preferred
        self.port = port if port is not None else preferred or previous or 0
        self.moved: SavedWeb = (
            {"moved_from": record["moved_from"], "move_reason": record["move_reason"]}
            if self.port == previous and "moved_from" in record and "move_reason" in record
            else {}
        )
        self.httpd: Loopback | None = None
        self.thread: threading.Thread | None = None
        self.url = ""
        self.origin = ""
        self.touched = time.monotonic()

    def start(self):
        if self.httpd:
            return self.url
        try:
            self.httpd = Loopback(("127.0.0.1", self.port), Handler)
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE or self.fixed:
                raise
            self.moved = {"moved_from": self.port, "move_reason": str(exc)}
            self.httpd = Loopback(("127.0.0.1", 0), Handler)
        self.httpd.owner = self
        self.port = self.httpd.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.url = self.origin + "/"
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


def reachable(url: str, registry: Registry) -> bool:
    """Our own page server answers: a stranger on the same port (a VM's forwarded server, another tool) does not count."""
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.username or parsed.password:
            return False
        with closing(http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=1)) as connection:
            connection.request("GET", "/api/ping")
            with connection.getresponse() as reply:
                record = json.load(reply)
                version = tuple(int(part) for part in record.get("version", "").split("."))
                return reply.status == 200 and record.get("root") == str(registry.root) and version >= upgrade.version()
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return False


def saved(registry: Registry) -> SavedWeb:
    try:
        record = json.loads(state_file(registry).read_text())
        return cast(SavedWeb, record) if isinstance(record, dict) else {}
    except (OSError, ValueError):
        return {}


def saved_url(registry: Registry) -> str:
    port = saved(registry).get("port")
    return f"http://127.0.0.1:{port}/" if port else ""


def replace_server(raw: ProcessIdentity) -> None:
    """Signal only the recorded process, and require its exit before replacement."""
    owned = OwnedProcess(raw["pid"], raw["pgid"], raw["start"], raw["boot"])
    seen = observe_owned(owned).kind
    if seen in {"gone", "different_process"}:
        return
    if seen != "matching":
        raise RuntimeError("cannot replace live page server: process identity " + seen)
    survivors = stop_pid(owned.pid, owned.start)
    if survivors or observe_owned(owned).kind != "gone":
        raise RuntimeError("cannot replace live page server: old process did not stop")


class Manage:
    """What an MCP server holds: finds the shared server, starting it detached when it is not running."""

    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self.url = ""

    def start(self) -> str:
        with ProcessLock.acquire_exclusive(self.registry.root / "web-start.lock", timeout=15):
            return self._start()

    def _start(self) -> str:
        url = saved_url(self.registry)
        record = saved(self.registry)
        live = bool(url) and reachable(url, self.registry)
        override_port = int(os.environ["DELEGATE_WEB_PORT"]) if "DELEGATE_WEB_PORT" in os.environ else machines.port()
        changed = bool(override_port) and override_port != record.get("port")
        if record.get("identity") and (not live or changed or tuple(record.get("version") or ()) < upgrade.version()):
            replace_server(record["identity"])
            live = False
        if not live:
            env = dict(stripped(os.environ), DELEGATE_DATA_DIR=str(self.registry.root), PYTHONPATH=str(Path(__file__).resolve().parents[1]))
            with tempfile.TemporaryFile() as diagnostics:
                child = invoke(
                    subprocess.Popen,
                    [sys.executable, "-B", "-m", "delegate.web"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=diagnostics,
                    env=env,
                    start_new_session=True,
                )
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if child.poll() is not None:
                        break
                    url = saved_url(self.registry)
                    if saved(self.registry).get("identity") != record.get("identity") and url and reachable(url, self.registry):
                        threading.Thread(target=child.wait, daemon=True).start()
                        self.url = url
                        return url
                    time.sleep(0.1)
                status = child.poll()
                reason = "readiness deadline exceeded" if status is None else f"child exited {status}"
                if status is None:
                    try:
                        who = identity(child.pid)
                        stop_pid(who["pid"], who["start"])
                        child.wait(timeout=3)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        reason += f"; cleanup failed: {exc}"
                diagnostics.seek(0)
                detail = diagnostics.read().decode(errors="replace").strip()
                raise RuntimeError(f"live page server did not start: {reason}; {detail or 'no child diagnostics'}")
        self.url = url
        return url


def serve() -> int:
    """Detached entry point: keep one fixed port; leave when idle and no worker is active."""
    os.umask(0o077)
    registry = Registry()
    try:
        lock = ProcessLock.acquire_exclusive(registry.root / "web.lock", timeout=0)
    except LockHeldError:
        return 0  # another page server of this data directory is already running
    hub = Hub(registry)
    forwards = tunnels.Owner()
    try:
        forwards.tick()
        hub.start()
        record = {"port": hub.port, "version": list(upgrade.version()), "identity": identity(os.getpid()), **hub.moved}
        atomic_write_json(state_file(registry), record)
        while True:
            time.sleep(3)
            forwards.tick()
            if time.monotonic() - hub.touched <= IDLE_SECONDS:
                continue
            if not any(row["liveness"]["state"] in console.ACTIVE for row in hub.data.sessions()):
                return 0
    finally:
        hub.close()
        forwards.close()
        lock.release()


if __name__ == "__main__":
    sys.exit(serve())
