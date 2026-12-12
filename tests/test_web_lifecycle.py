"""Socket-free replacement tests: full ownership and acceptable listener versions."""

import json
import unittest
from unittest.mock import MagicMock, patch

import hermetic  # noqa: F401
from stream_proc import ProcessObservation

from delegate import upgrade, web
from delegate.registry import Registry

IDENTITY = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "previous-boot"}


class Replacement(unittest.TestCase):
    def test_boot_mismatch_never_signals(self):
        with patch("stream_proc.owned.proctable.boot_id", return_value="new-boot"), patch("delegate.web.stop_pid") as stop:
            with self.assertRaisesRegex(RuntimeError, "identity different_process"):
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
            patch("delegate.web.time.monotonic", side_effect=[0, 6]),
            self.assertRaisesRegex(RuntimeError, "did not start"),
        ):
            manager.start()
        self.assertEqual(manager.url, "")

    def test_ping_refuses_non_loopback_and_non_http_urls(self):
        registry = Registry()
        for url in ("file:///tmp/ping", "https://127.0.0.1/", "http://example.invalid/", "http://user@127.0.0.1/"):
            with self.subTest(url=url), patch("delegate.web.http.client.HTTPConnection") as connection:
                self.assertFalse(web.reachable(url, registry))
                connection.assert_not_called()
