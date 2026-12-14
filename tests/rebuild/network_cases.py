"""Owner-run loopback/native integration: no accounts or model calls.

PYTHONPATH=src uv run --locked python -B -m unittest discover -s tests/rebuild -p network_cases.py -v
A denied bind is a failure and stops setup; no sandbox bypass or skip.
"""

from __future__ import annotations

import http.client
import json
import os
import queue
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import override
from unittest.mock import patch
from urllib.parse import urlsplit

from stream_proc import OwnedProcess, observe_owned, stop_pid

from delegate.process import invoke
from delegate.registry import Record, Registry, identity
from delegate.web import Hub, Manage, reachable, saved_url
from delegate.worker import stop

ROOT = Path(__file__).resolve().parents[2]


def install_fake_claude(home: Path, scenario: str = "stall"):
    """The installed CLI answers readiness probes separately from worker runs."""
    binary = home / "bin/claude"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text(
        f"#!{sys.executable}\n"
        "import json,runpy,sys\n"
        f"sys.path.insert(0, {str(ROOT / 'src')!r})\n"
        'if sys.argv[1:] == ["auth", "status"]:\n'
        '    print(json.dumps({"loggedIn": True}))\n'
        "    sys.exit(0)\n"
        f'sys.argv=["fake",{scenario!r}]\n'
        f'runpy.run_path({str(ROOT / "tests/fakes/fake_agent.py")!r},run_name="__main__")\n'
    )
    binary.chmod(0o700)
    return binary


def wait_for[T](fn: Callable[[], T | None]) -> T:
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(0.03)
    raise AssertionError("condition timed out")


class LoopbackTests(unittest.TestCase):
    @classmethod
    @override
    def setUpClass(cls):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", 0))
            except OSError as exc:
                raise RuntimeError(f"Loopback bind denied; stop and run unsandboxed: {exc}") from exc

    @override
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        env = patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "DELEGATE_DATA_DIR": str(self.home / "data"),
                "CLAUDE_CODE_SESSION_ID": "parent_a",
                "DELEGATE_WEB_PORT": "0",
                "DELEGATE_NOTIFY": "0",
                "PATH": str(self.home / "bin"),
                "XDG_CONFIG_HOME": str(self.home / "config"),
                "XDG_DATA_HOME": str(self.home / "share"),
                "CODEX_HOME": str(self.home / "codex"),
                "PYTHONPATH": str(ROOT / "src"),
            },
            clear=True,
        )
        env.start()
        self.addCleanup(env.stop)

    def test_origin_host_and_no_file_route(self):
        manage = Hub(Registry())
        self.addCleanup(manage.close)
        self.assertIsNone(manage.httpd)
        url = urlsplit(manage.start())
        self.assertEqual(manage.start(), manage.url)

        def request(method: str, path: str, headers: dict[str, str] | None = None, data: str | None = None):
            conn = http.client.HTTPConnection(url.hostname or "", url.port, timeout=3)
            try:
                conn.request(method, path, body=data, headers=headers or {})
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()

        api = "/api/"
        self.assertEqual(request("GET", "/nope")[0], 404)
        self.assertEqual(request("GET", api + "ping")[0], 200)
        self.assertEqual(request("GET", api + "ping", {"Origin": "http://evil.test"})[0], 403)
        self.assertEqual(request("GET", api + "ping", {"Host": "evil.test"})[0], 403)
        self.assertEqual(request("GET", "/../../etc/passwd")[0], 404)
        self.assertEqual(request("POST", api + "stop", data="{}")[0], 403)
        self.assertEqual(request("POST", api + "stop", {"Origin": "null"}, "{}")[0], 403)
        self.assertEqual(request("POST", "/bad/api/stop", {"Origin": manage.origin}, "{}")[0], 404)
        with patch("delegate.web.worker.stop", return_value={"survivors": [], "uncertain": False}) as stopping:
            code, body = request("POST", api + "stop", {"Origin": manage.origin}, json.dumps({"session": "session-id"}))
            self.assertEqual(code, 200, body)
            stopping.assert_called_once_with("session-id")
        self.assertEqual(request("POST", api + "stop", {"Origin": manage.origin}, json.dumps({"path": "/etc/passwd"}))[0], 400)
        with patch("delegate.web.DIST", self.home / "missing-console"):
            self.assertEqual(request("GET", "/"), (503, b"console not built"))
        manage.close()
        if manage.thread is None:
            raise AssertionError
        self.assertFalse(manage.thread.is_alive())
        with socket.socket() as probe:
            self.assertNotEqual(probe.connect_ex((url.hostname, url.port)), 0)

    def test_older_page_server_is_replaced(self):
        manage = Manage(Registry())
        url = manage.start()
        shared = Registry().root / "web.json"
        first = json.loads(shared.read_text())

        def stop_shared():
            who = json.loads(shared.read_text())["identity"]
            stop_pid(who["pid"], who["start"])

        self.addCleanup(stop_shared)
        shared.write_text(json.dumps(first | {"version": [0]}))
        again = manage.start()
        second = json.loads(shared.read_text())
        self.assertNotEqual(first["identity"]["pid"], second["identity"]["pid"])
        self.assertTrue(reachable(again, Registry()))
        self.assertEqual(url, again)

    def shared_manager(self):
        registry = Registry()

        def cleanup():
            record = json.loads((registry.root / "web.json").read_text())
            who = record["identity"]
            stop_pid(who["pid"], who["start"])

        self.addCleanup(cleanup)
        return Manage(registry)

    def test_busy_foreign_port_falls_back_once_then_sticks(self):
        with patch.dict(os.environ, DELEGATE_DATA_DIR=str(self.home / "foreign")):
            foreign = Hub(Registry(), 0)
        foreign.start()
        self.addCleanup(foreign.close)
        os.environ["DELEGATE_WEB_PORT"] = str(foreign.port)
        manager = self.shared_manager()
        url = manager.start()
        shared = Registry().root / "web.json"
        first = json.loads(shared.read_text())
        self.assertNotEqual(first["port"], foreign.port)
        self.assertEqual(first["moved_from"], foreign.port)
        self.assertIn("in use", first["move_reason"].lower())
        self.assertEqual(manager.start(), url)
        shared.write_text(json.dumps(first | {"version": [0]}))
        self.assertEqual(manager.start(), url)
        self.assertTrue(reachable(foreign.url, foreign.registry))

    def test_explicit_port_wins_over_saved_port(self):
        manager = self.shared_manager()
        old = manager.start()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            preferred = probe.getsockname()[1]
        os.environ["DELEGATE_WEB_PORT"] = str(preferred)
        self.assertEqual(manager.start(), f"http://127.0.0.1:{preferred}/")
        self.assertNotEqual(manager.url, old)

    def test_dead_identity_restarts_on_saved_port(self):
        manager = self.shared_manager()
        url = manager.start()
        shared = Registry().root / "web.json"
        first = json.loads(shared.read_text())
        who = first["identity"]
        stop_pid(who["pid"], who["start"])
        self.assertEqual(manager.start(), url)
        self.assertNotEqual(json.loads(shared.read_text())["identity"], who)

    def test_concurrent_starts_share_server(self):
        manager = self.shared_manager()
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = [pool.submit(Manage(manager.registry).start) for _ in range(2)]
            urls = [future.result() for future in pending]
        self.assertEqual(urls[0], urls[1])
        first = json.loads((manager.registry.root / "web.json").read_text())
        self.assertEqual(manager.start(), urls[0])
        self.assertEqual(json.loads((manager.registry.root / "web.json").read_text())["identity"], first["identity"])

    def start_stdio(self):
        identity(os.getpid())  # Never fake native identity for process lifetime tests.
        install_fake_claude(self.home)
        proc = invoke(
            subprocess.Popen,
            [sys.executable, "-B", str(ROOT / "src/delegate/server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        stdin, stdout, stderr = proc.stdin, proc.stdout, proc.stderr
        if not (stdin and stdout and stderr):
            raise AssertionError
        self.addCleanup(stderr.close)
        self.addCleanup(stdout.close)
        self.addCleanup(stdin.close)

        def call(method: str, params: Record | None = None):
            stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n")
            stdin.flush()
            self.assertTrue(select.select([stdout], [], [], 12)[0], "stdio timed out")
            frame = json.loads(stdout.readline())
            self.assertNotIn("error", frame)
            return frame["result"]

        self.assertIn("serverInfo", call("initialize", {"capabilities": {"extensions": {"io.modelcontextprotocol/ui": {}}}}))
        self.assertEqual(len(call("tools/list")["tools"]), 4)
        result = call("tools/call", {"name": "run", "arguments": {"brief": "fake task", "role": "scout", "model": "claude:fixture"}})
        self.assertFalse(result["isError"], result)
        session = result["_meta"]["delegate/files"][0]["session"]
        self.addCleanup(lambda: stop(session))
        shared = json.loads((Registry().root / "web.json").read_text())["identity"]
        self.addCleanup(lambda: stop_pid(shared["pid"], shared["start"]))
        registry = Registry()
        wait_for(lambda: registry.read(registry.path(session), "state.json").get("worker"))
        return proc, call, session, result["_meta"]["delegate/url"]

    def test_real_stdio_run_scopes_and_stop(self):
        proc, call, session, _url = self.start_stdio()
        for scope in ("all", "this"):
            result = call("tools/call", {"name": "sessions", "arguments": {"scope": scope}})
            self.assertIn(session[:8], result["content"][0]["text"])
            self.assertNotIn("structuredContent", result)
        result = call("tools/call", {"name": "stop", "arguments": {"session": session}})
        self.assertFalse(result["isError"], result)
        if proc.stdin is None:
            raise AssertionError
        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=5), 0)

    def check_exit(self, sigterm: bool):
        proc, _call, session, url = self.start_stdio()
        scoped = Registry()
        directory = scoped.path(session)
        owned = scoped.read(directory, "state.json")["worker"]
        if sigterm:
            proc.send_signal(signal.SIGTERM)
        else:
            if proc.stdin is None:
                raise AssertionError
            proc.stdin.close()
        self.assertEqual(proc.wait(timeout=5), 0)
        if owned is None:
            self.fail("running session must have a worker")
        self.assertEqual(observe_owned(OwnedProcess(owned["pid"], owned["pgid"], owned["start"], owned["boot"])).kind, "matching")
        # The shared live page outlives the MCP server that started it, at the same URL.
        self.assertEqual(saved_url(scoped), url)
        self.assertTrue(reachable(url, scoped))
        report = stop(session)
        self.assertEqual(report["survivors"], [])
        self.assertFalse(report["uncertain"])

    def test_eof_leaves_page_and_worker_running(self):
        self.check_exit(False)

    def test_sigterm_leaves_page_and_worker_running(self):
        self.check_exit(True)


class HotUpgradeTests(unittest.TestCase):
    """Matching locks allow swaps; changed or unavailable locks require a reconnect, and broken code is refused."""

    def install(self, base: Path, version: str, marker: str, broken: bool = False, lock: bytes | None = b"fixture lock\n") -> Path:
        target = base / "iorlas-delegate" / version
        shutil.copytree(ROOT / "src", target / "src", ignore=shutil.ignore_patterns("__pycache__"))
        if lock is not None:
            (target / "uv.lock").write_bytes(lock)
        (target / ".claude-plugin").mkdir()
        (target / ".claude-plugin/plugin.json").write_text(json.dumps({"version": version}))
        server = target / "src/delegate/server.py"
        server.write_text(server.read_text().replace('"sessions": "', '"sessions": "' + marker + " "))
        server.write_text(server.read_text().replace("self.web.start()", "self.web.url = 'http://fixture/'"))
        if broken:
            server.write_text("raise RuntimeError('broken release')\n")
        return target

    def start(self, first: Path, base: Path):
        proc = invoke(
            subprocess.Popen,
            [sys.executable, "-B", str(first / "src/delegate/server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ, DELEGATE_DATA_DIR=str(base / "data"), HOME=str(base)),
        )

        def close():
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()

        self.addCleanup(close)

        def ask(number: int, method: str = "tools/list", params: Record | None = None):
            if not (proc.stdin and proc.stdout):
                raise AssertionError
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}}) + "\n")
            proc.stdin.flush()
            frames = []
            deadline = time.monotonic() + 5
            while True:
                remaining = deadline - time.monotonic()
                received = queue.Queue()
                threading.Thread(target=lambda received=received: received.put(proc.stdout.readline()), daemon=True).start()
                try:
                    line = received.get(timeout=max(0, remaining))
                except queue.Empty:
                    self.fail(f"timed out waiting for MCP reply id={number}, method={method}")
                self.assertTrue(line, "server exited before replying")
                frame = json.loads(line)
                frames.append(frame)
                if frame.get("id") == number:
                    return frames

        return ask

    def test_swap_notify_and_refuse_broken(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            first = self.install(base, "1.0.0", "ONE")
            ask = self.start(first, base)

            def text(frames: list[Record]):
                result = frames[-1]["result"]
                if not isinstance(result, dict):
                    self.fail("expected a JSON-RPC result object")
                return result["tools"][1]["description"]

            self.assertIn("ONE", text(ask(1)))
            self.install(base, "1.0.1", "TWO", broken=True)
            self.assertIn("ONE", text(ask(2)))  # broken release refused, old code answers
            self.install(base, "1.0.2", "THREE")
            frames = ask(3)
            self.assertEqual(frames[0]["method"], "notifications/tools/list_changed")
            self.assertIn("THREE", text(frames))
            self.assertEqual(len(ask(4)), 1)  # a swap is announced once

    def test_changed_or_missing_lock_keeps_code_and_reports_reconnect(self):
        for old_lock, new_lock in ((b"same\n", b"changed\n"), (b"same\n", b"same"), (b"same\n", None), (None, b"same\n")):
            with self.subTest(old_lock=old_lock, new_lock=new_lock), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                first = self.install(base, "1.0.0", "ONE", lock=old_lock)
                ask = self.start(first, base)
                ask(1)
                self.install(base, "1.0.1", "TWO", lock=new_lock)
                frames = ask(2)
                self.assertEqual(len(frames), 1)  # no list_changed when the environment cannot serve the new release
                self.assertIn("ONE", frames[0]["result"]["tools"][1]["description"])
                for number, name in ((3, "sessions"), (4, "unknown")):
                    frames = ask(number, "tools/call", {"name": name, "arguments": {}})
                    self.assertEqual(len(frames), 1)
                    text = frames[0]["result"]["content"][0]["text"]
                    self.assertEqual(text.count("Update ready: reconnect the delegate server to apply it."), 1)
