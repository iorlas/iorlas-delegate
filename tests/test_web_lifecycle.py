"""Socket-free replacement tests: full ownership and acceptable listener versions."""

import errno
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import hermetic  # noqa: F401
from stream_proc import ProcessObservation

from delegate import upgrade, web
from delegate.records import SavedWeb
from delegate.registry import Registry

IDENTITY = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "previous-boot"}


class Replacement(unittest.TestCase):
    def test_port_preference_and_saved_fallback(self):
        registry = Registry()
        with (
            tempfile.TemporaryDirectory() as config,
            patch.dict(os.environ, {"XDG_CONFIG_HOME": config}, clear=True),
            patch("delegate.web.saved", return_value={}),
        ):
            self.assertEqual(web.Hub(registry).port, web.PORT)
        record: SavedWeb = {"port": 55123}
        with patch("delegate.web.saved", return_value=record), patch.dict(os.environ, DELEGATE_WEB_PORT="55234"):
            self.assertEqual(web.Hub(registry).port, 55234)
            record.update(moved_from=55234, move_reason="Address already in use")
            hub = web.Hub(registry)
            self.assertEqual(hub.port, 55234)
            self.assertEqual(hub.moved, {})

    def test_busy_port_falls_back_without_waiting(self):
        busy = OSError(errno.EADDRINUSE, "Address already in use")
        hub = web.Hub(Registry(), 55123)
        with (
            patch("delegate.web.Loopback", side_effect=[busy, MagicMock(server_port=55234)]) as listener,
            patch("delegate.web.time.sleep") as sleep,
            patch("delegate.web.threading.Thread"),
        ):
            self.assertEqual(hub.start(), "http://127.0.0.1:55234/")
        self.assertEqual([call.args[0][1] for call in listener.call_args_list], [55123, 0])
        sleep.assert_not_called()
        self.assertEqual(hub.moved["moved_from"], 55123)

    def test_free_port_is_retained(self):
        hub = web.Hub(Registry(), 55123)
        with (
            patch("delegate.web.Loopback", return_value=MagicMock(server_port=55123)) as listener,
            patch("delegate.web.time.sleep"),
            patch("delegate.web.threading.Thread"),
        ):
            self.assertEqual(hub.start(), "http://127.0.0.1:55123/")
        self.assertEqual(hub.moved, {})
        listener.assert_called_once()

    def test_bind_denial_is_reported_without_fallback(self):
        hub = web.Hub(Registry(), 55123)
        with (
            patch("delegate.web.Loopback", side_effect=PermissionError(errno.EACCES, "denied")) as listener,
            self.assertRaises(PermissionError),
        ):
            hub.start()
        listener.assert_called_once()

    def test_non_object_record_is_stale(self):
        registry = Registry()
        registry.root.mkdir(parents=True, exist_ok=True)
        web.state_file(registry).write_text("null")
        self.assertEqual(web.saved(registry), {})

    def test_boot_mismatch_never_signals(self):
        with patch("stream_proc.owned.proctable.boot_id", return_value="new-boot"), patch("delegate.web.stop_pid") as stop:
            web.replace_server(IDENTITY)
            stop.assert_not_called()

    def test_surviving_process_is_explicit_failure(self):
        with (
            patch("delegate.web.observe_owned", return_value=ProcessObservation("matching")),
            patch("delegate.web.stop_pid", return_value=[7654321]),
            self.assertRaisesRegex(RuntimeError, "old process did not stop"),
        ):
            web.replace_server(IDENTITY)

    def test_full_identity_observed_before_stop(self):
        with (
            patch("delegate.web.observe_owned", side_effect=[ProcessObservation("matching"), ProcessObservation("gone")]) as observe,
            patch("delegate.web.stop_pid", return_value=()) as stop,
        ):
            web.replace_server(IDENTITY)
        self.assertEqual(observe.call_args_list[0].args[0].boot, "previous-boot")
        stop.assert_called_once_with(7654321, "123")

    def test_old_ping_is_not_reachable(self):
        registry = Registry()
        reply = MagicMock()
        reply.__enter__.return_value = reply
        reply.status = 200
        for version, acceptable in (("0.0.0", False), (".".join(map(str, upgrade.version())), True)):
            reply.read.return_value = json.dumps({"root": str(registry.root), "version": version})
            with patch("delegate.web.http.client.HTTPConnection") as connection:
                connection.return_value.getresponse.return_value = reply
                self.assertEqual(web.reachable("http://127.0.0.1/", registry), acceptable)

    def test_surviving_old_listener_never_accepted_as_startup(self):
        registry = Registry()
        manager = web.Manage(registry)
        with (
            patch("delegate.web.saved", return_value={"port": 123, "version": [0, 0, 0], "identity": IDENTITY}),
            patch("delegate.web.replace_server"),
            patch("delegate.web.reachable", return_value=False),
            patch("delegate.web.subprocess.Popen"),
            patch("delegate.web.ProcessLock.acquire_exclusive"),
            patch("delegate.web.time.monotonic", side_effect=[0, 11]),
            self.assertRaisesRegex(RuntimeError, "did not start"),
        ):
            manager.start()
        self.assertEqual(manager.url, "")

    def test_replacement_waits_for_new_identity_publication(self):
        registry = Registry()
        old = {"port": 55123, "version": [0], "identity": IDENTITY}
        new = old | {"identity": IDENTITY | {"pid": 7654322}}
        with (
            patch("delegate.web.saved_url", return_value="http://127.0.0.1:55123/"),
            patch("delegate.web.saved", side_effect=[old, old, new]),
            patch("delegate.web.replace_server"),
            patch("delegate.web.reachable", return_value=True),
            patch("delegate.web.subprocess.Popen", return_value=MagicMock(poll=MagicMock(return_value=None))),
            patch("delegate.web.ProcessLock.acquire_exclusive"),
            patch("delegate.web.time.monotonic", side_effect=[0, 0, 1]),
            patch("delegate.web.time.sleep") as sleep,
        ):
            self.assertEqual(web.Manage(registry).start(), "http://127.0.0.1:55123/")
        sleep.assert_called_once_with(0.1)

    def test_ping_refuses_non_loopback_and_non_http_urls(self):
        registry = Registry()
        for url in ("file:///tmp/ping", "https://127.0.0.1/", "http://example.invalid/", "http://user@127.0.0.1/"):
            with self.subTest(url=url), patch("delegate.web.http.client.HTTPConnection") as connection:
                self.assertFalse(web.reachable(url, registry))
                connection.assert_not_called()
