"""Refresh is separate from snapshots and throttled even across simultaneous callers."""

import io
import json
import os
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.harnesses import codex_quota
from any_agent.quota import QuotaReading, QuotaWindow

from delegate import quota, quota_refresh
from delegate.__main__ import main


class Refresh(unittest.TestCase):
    def test_cli_on_old_shelf_is_a_successful_explicit_noop(self):
        with patch.object(codex_quota, "read_fresh", None, create=True), patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(main(["feed", "limits", "--refresh"]), 0)
        self.assertIn("fresh reader unavailable", out.getvalue())

    def test_ttl_atomic_cache_and_snapshot_never_spawns(self):
        reading = QuotaReading(at=1000, windows=(QuotaWindow(name="primary", used_percent=76, window_minutes=10080),))
        with (
            patch.object(codex_quota, "read_fresh", return_value=(reading,), create=True) as fresh,
            patch.object(quota_refresh.time, "time", return_value=1000),
        ):
            self.assertEqual(main(["feed", "limits", "--refresh"]), 0)
            self.assertEqual(main(["feed", "limits", "--refresh"]), 0)
            self.assertEqual(fresh.call_count, 1)
            with patch("subprocess.Popen", side_effect=AssertionError("snapshot spawned")):
                found = quota.snapshot()["codex"]
            self.assertEqual(found["at"], 1000)
            self.assertEqual(found["windows"][0]["used"], 76)
        path = Path(os.environ["DELEGATE_DATA_DIR"]) / "quota-refresh.json"
        self.assertEqual(set(json.loads(path.read_text())), {"attempted_at", "readings"})
        with patch.object(codex_quota, "read_fresh", return_value=(), create=True) as fresh:
            with patch.object(quota_refresh.time, "time", return_value=1299):
                quota_refresh.refresh()
            fresh.assert_not_called()
            with patch.object(quota_refresh.time, "time", return_value=1300):
                quota_refresh.refresh()
                quota_refresh.refresh()
            fresh.assert_called_once()
        self.assertEqual(quota.snapshot()["codex"], found)

    def test_concurrent_refresh_is_nonblocking_and_calls_reader_once(self):
        entered, release = threading.Event(), threading.Event()

        def reader(_env):
            entered.set()
            self.assertTrue(release.wait(5))
            return ()

        with patch.object(codex_quota, "read_fresh", reader, create=True):
            first = threading.Thread(target=quota_refresh.refresh)
            first.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(quota_refresh.refresh(), "refresh already running")
            finally:
                release.set()
                first.join(5)
            self.assertFalse(first.is_alive())

    def test_corrupt_cache_is_ignored(self):
        path = Path(os.environ["DELEGATE_DATA_DIR"]) / "quota-refresh.json"
        path.write_text('{"readings":{"codex":{"at":"invalid","windows":[]}}}')
        self.assertEqual(quota.snapshot(), {})
