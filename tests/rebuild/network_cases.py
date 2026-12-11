"""Owner-run loopback/native integration: no accounts or model calls.

PYTHONPATH=src python3 -B -m unittest discover -s tests/rebuild -p network_cases.py -v
A denied bind is a failure and stops setup; no sandbox bypass or skip.
"""

import http.client
import json
import os
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import delegate  # noqa: F401  (puts the vendored shelf packages on sys.path)

# isort: split

from stream_proc import OwnedProcess, observe_owned, stop_pid

from delegate.registry import Registry, identity
from delegate.web import Hub, reachable, saved_url
from delegate.worker import stop

ROOT = Path(__file__).resolve().parents[2]


def install_fake_claude(home, scenario="stall"):
    """The installed CLI answers readiness probes separately from worker runs."""
    binary = home / "bin/claude"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text(
        f"#!{sys.executable}\n"
        "import json,runpy,sys\n"
        'if sys.argv[1:] == ["auth", "status"]:\n'
        '    print(json.dumps({"loggedIn": True}))\n'
        "    sys.exit(0)\n"
        f'sys.argv=["fake",{scenario!r}]\n'
        f'runpy.run_path({str(ROOT / "tests/fakes/fake_agent.py")!r},run_name="__main__")\n'
    )
    binary.chmod(0o700)
    return binary


def wait_for(fn):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(0.03)
    raise AssertionError("condition timed out")


class LoopbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", 0))
            except OSError as exc:
                raise RuntimeError(f"Loopback bind denied; stop and run unsandboxed: {exc}") from exc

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

    def test_token_origin_host_and_no_file_route(self):
        manage = Hub(Registry())
        self.addCleanup(manage.close)
        self.assertIsNone(manage.httpd)
        url = urlsplit(manage.start())
        self.assertEqual(manage.start(), manage.url)

        def request(method, path, headers=None, data=None):
            conn = http.client.HTTPConnection(url.hostname or "", url.port, timeout=3)
            try:
                conn.request(method, path, body=data, headers=headers or {})
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()

        api = url.path + "/api/"
        self.assertEqual(request("GET", "/api/sessions")[0], 404)
        self.assertEqual(request("GET", api + "sessions")[0], 200)
        self.assertEqual(request("GET", api + "sessions", {"Origin": "http://evil.test"})[0], 403)
        self.assertEqual(request("GET", api + "sessions", {"Host": "evil.test"})[0], 403)
        self.assertEqual(request("GET", url.path + "/../../etc/passwd")[0], 404)
        self.assertEqual(request("POST", api + "stop", data="{}")[0], 403)
        self.assertEqual(request("POST", api + "stop", {"Origin": "null"}, "{}")[0], 403)
        self.assertEqual(request("POST", "/bad/api/stop", {"Origin": manage.origin}, "{}")[0], 404)
        with patch("delegate.web.worker.stop", return_value={"survivors": [], "uncertain": False}) as stopping:
            code, body = request("POST", api + "stop", {"Origin": manage.origin}, json.dumps({"session": "session-id"}))
            self.assertEqual(code, 200, body)
            stopping.assert_called_once_with("session-id")
        self.assertEqual(request("POST", api + "stop", {"Origin": manage.origin}, json.dumps({"path": "/etc/passwd"}))[0], 400)
        self.assertEqual(request("GET", url.path)[0], 200)
        manage.close()
        assert manage.thread is not None
        self.assertFalse(manage.thread.is_alive())
        with socket.socket() as probe:
            self.assertNotEqual(probe.connect_ex((url.hostname, url.port)), 0)

    def start_stdio(self):
        identity(os.getpid())  # Never fake native identity for process lifetime tests.
        install_fake_claude(self.home)
        proc = subprocess.Popen(
            [sys.executable, "-B", str(ROOT / "src/delegate/server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        stdin, stdout, stderr = proc.stdin, proc.stdout, proc.stderr
        assert stdin and stdout and stderr
        self.addCleanup(stderr.close)
        self.addCleanup(stdout.close)
        self.addCleanup(stdin.close)

        def call(method, params=None):
            stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n")
            stdin.flush()
            self.assertTrue(select.select([stdout], [], [], 12)[0], "stdio timed out")
            frame = json.loads(stdout.readline())
            self.assertNotIn("error", frame)
            return frame["result"]

        self.assertIn("serverInfo", call("initialize", {"capabilities": {"extensions": {"io.modelcontextprotocol/ui": {}}}}))
        self.assertEqual(len(call("tools/list")["tools"]), 4)
        result = call(
            "tools/call", {"name": "run", "arguments": {"brief": "fake task", "harness": "claude", "model": "fixture", "effort": "low"}}
        )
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
            self.assertIn(session, result["content"][0]["text"])
            self.assertNotIn("structuredContent", result)
        result = call("tools/call", {"name": "stop", "arguments": {"session": session}})
        self.assertFalse(result["isError"], result)
        assert proc.stdin is not None
        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=5), 0)

    def check_exit(self, sigterm):
        proc, _call, session, url = self.start_stdio()
        scoped = Registry()
        directory = scoped.path(session)
        owned = scoped.read(directory, "state.json")["worker"]
        if sigterm:
            proc.send_signal(signal.SIGTERM)
        else:
            assert proc.stdin is not None
            proc.stdin.close()
        self.assertEqual(proc.wait(timeout=5), 0)
        self.assertEqual(observe_owned(OwnedProcess(**owned)).kind, "matching")
        # The shared live page outlives the MCP server that started it, at the same URL.
        self.assertEqual(saved_url(scoped), url)
        self.assertTrue(reachable(url))
        report = stop(session)
        self.assertEqual(report["survivors"], [])
        self.assertFalse(report["uncertain"])

    def test_eof_leaves_page_and_worker_running(self):
        self.check_exit(False)

    def test_sigterm_leaves_page_and_worker_running(self):
        self.check_exit(True)
