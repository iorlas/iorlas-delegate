"""Owned tunnel lifecycle through a fake ssh executable; loopback only."""

import json
import os
import socket
import subprocess
import sys
import unittest
from pathlib import Path
from typing import cast, override
from unittest.mock import patch

import hermetic
from app_dirs import config_dir
from stream_proc import ProcessObservation
from waiting import HANG_CAP, wait_for

from delegate import machines, tunnels, web
from delegate.process import invoke
from delegate.records import ProcessIdentity, Record, Session
from delegate.registry import Registry

FAKE = """import json, pathlib, select, socket, socketserver, sys
path = pathlib.Path(__file__)
with path.with_suffix('.log').open('a') as log:
    log.write(json.dumps(sys.argv[1:]) + '\\n')
forward = sys.argv[sys.argv.index('-L') + 1].split(':')
class Proxy(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.create_connection(('127.0.0.1', int(forward[3])), timeout=2) as remote:
            peers = (self.request, remote)
            while True:
                ready, _, _ = select.select(peers, [], [], 2)
                if not ready:
                    return
                for source in ready:
                    data = source.recv(65536)
                    if not data:
                        return
                    (remote if source is self.request else self.request).sendall(data)
class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
with Server(('127.0.0.1', int(forward[1])), Proxy) as server:
    server.serve_forever()
"""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class Tunnels(unittest.TestCase):
    @override
    def setUp(self):
        self.home = Path.home()
        self.assertTrue(self.home.is_relative_to(hermetic.ROOT))
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.fake = self.bin / "ssh"
        self.fake.write_text(f"#!{sys.executable}\n" + FAKE)
        self.fake.chmod(0o700)
        self.enterContext(patch.dict(os.environ, PATH=str(self.bin), DELEGATE_WEB_PORT="0"))
        self.config = config_dir("delegate")
        self.config.mkdir(parents=True, exist_ok=True)
        self.peer = web.Hub(Registry(), 0)
        self.peer.start()
        self.addCleanup(self.peer.close)
        self.machine: Record = {"name": "sol", "port": free_port(), "ssh": "devbox", "remote_port": self.peer.port}
        self.write([self.machine])
        self.owner = tunnels.Owner()
        self.addCleanup(self.owner.close)

    def write(self, value: object) -> None:
        (self.config / "machines.json").write_text(json.dumps(value))

    def ready(self) -> bool:
        try:
            return machines.read(self.machine, "/api/ping")["machines"] == 1
        except OSError:
            return False

    def test_single_owner_restart_and_config_removal(self):
        self.owner.tick()
        wait_for(self.ready)
        first = self.owner.children["sol"]
        second_owner = tunnels.Owner()
        self.addCleanup(second_owner.close)
        second_owner.tick()
        self.assertEqual(second_owner.children, {})
        self.owner.tick()
        self.assertIs(self.owner.children["sol"], first)
        command = json.loads(self.fake.with_suffix(".log").read_text().splitlines()[0])
        for flag in ("-T", "-N", "RemoteCommand=none", "BatchMode=yes", "ExitOnForwardFailure=yes", "ServerAliveInterval=15"):
            self.assertIn(flag, command)
        self.assertIn(f"127.0.0.1:{self.machine['port']}:127.0.0.1:{self.peer.port}", command)
        self.assertEqual(command[-1], "devbox")
        tunnels.stop(cast(ProcessIdentity, self.owner.records["sol"]["identity"]))
        first.wait(timeout=3)
        self.owner.tick()
        wait_for(self.ready)
        self.assertNotEqual(self.owner.children["sol"].pid, first.pid)
        self.write([])
        child = self.owner.children["sol"]
        self.owner.tick()
        self.assertIsNotNone(child.poll())
        self.assertEqual(json.loads(self.owner.path.read_text()), {})

    def test_new_owner_cleans_exact_orphan_before_starting_replacement(self):
        self.owner.tick()
        wait_for(self.ready)
        first = self.owner.children["sol"]
        lock = self.owner.lock
        if lock is None:
            self.fail("owner did not acquire lock")
        lock.release()
        self.owner.lock = None  # simulate abrupt owner loss; durable identity remains
        replacement = tunnels.Owner()
        self.addCleanup(replacement.close)
        replacement.tick()
        first.wait(timeout=3)
        wait_for(self.ready)
        self.assertNotEqual(replacement.children["sol"].pid, first.pid)
        with (
            patch("delegate.tunnels.observe_owned", return_value=ProcessObservation("different_process")),
            patch("delegate.tunnels.stop_pid") as stop,
        ):
            tunnels.stop({"pid": first.pid, "pgid": first.pid, "start": "old", "boot": "old"})
            stop.assert_not_called()

    def test_invalid_host_options_and_ports_are_rejected(self):
        for host in ("-oProxyCommand=bad", "devbox -v", "devbox\nother", "user@host", ""):
            self.write([{**self.machine, "ssh": host}])
            with self.assertRaises(ValueError):
                machines.config()
        for port in (0, True, 65536, "57392"):
            self.write([{**self.machine, "remote_port": port}])
            with self.assertRaises(ValueError):
                machines.config()
        self.write([{k: v for k, v in self.machine.items() if k != "remote_port"}])
        self.assertIn(f"127.0.0.1:{self.machine['port']}:127.0.0.1:57392", tunnels.argv(machines.config()[0]))

    def test_missing_ssh_does_not_prevent_local_console(self):
        self.fake.unlink()
        self.owner.tick()
        self.assertEqual(self.owner.children, {})
        self.assertEqual(machines.merge({"rows": []}, "overview")["rows"], [])

    def test_idle_server_closes_its_tunnel_owner(self):
        with (
            patch("delegate.web.Hub") as hub,
            patch("delegate.web.tunnels.Owner") as owner,
            patch("delegate.web.ProcessLock.acquire_exclusive") as lock,
            patch("delegate.web.atomic_write_json"),
            patch("delegate.web.time.sleep"),
            patch("delegate.web.time.monotonic", return_value=web.IDLE_SECONDS + 1),
        ):
            hub.return_value.touched = 0
            hub.return_value.data.sessions.return_value = list[Session]()
            self.assertEqual(web.serve(), 0)
        owner.return_value.close.assert_called_once()
        hub.return_value.close.assert_called_once()
        lock.return_value.release.assert_called_once()

    def test_pane_alone_starts_and_touches_owner_and_upgrade_has_no_duplicate(self):
        registry = Registry()

        def cleanup() -> None:
            if who := web.saved(registry).get("identity"):
                web.replace_server(who)
            orphan = tunnels.Owner()
            if orphan.acquire():
                orphan.close()

        self.addCleanup(cleanup)
        command = [sys.executable, "-m", "delegate", "feed", "snapshot"]
        self.enterContext(patch.dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src")))
        invoke(subprocess.run, command, check=True, capture_output=True, timeout=HANG_CAP)
        wait_for(self.ready)
        old = web.saved(registry)
        first = json.loads((self.config / "tunnels.json").read_text())["sol"]["identity"]["pid"]
        # Pane polling reuses the same owner and reaches the forwarded machine without a browser.
        result = invoke(subprocess.run, command, check=True, capture_output=True, timeout=HANG_CAP)
        self.assertEqual(json.loads(result.stdout)["machines"][1]["status"], "ok")
        self.assertEqual(web.saved(registry)["identity"], old["identity"])
        web.state_file(registry).write_text(json.dumps({**old, "version": [0]}))
        invoke(subprocess.run, command, check=True, capture_output=True, timeout=HANG_CAP)
        wait_for(self.ready)
        second = json.loads((self.config / "tunnels.json").read_text())["sol"]["identity"]["pid"]
        self.assertNotEqual(first, second)
