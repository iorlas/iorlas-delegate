"""Bounded, read-time conversation titles; no host accounts required."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import override
from unittest.mock import patch

import hermetic  # noqa: F401
from sessions import session_record

from delegate import launcher

ID = "12345678-1234-1234-1234-123456789abc"


class Launcher(unittest.TestCase):
    @override
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.patch = patch.dict(
            os.environ, HOME=str(self.home), CLAUDE_CONFIG_DIR=str(self.home / ".claude"), CODEX_HOME=str(self.home / "custom-codex")
        )
        self.patch.start()
        self.addCleanup(self.patch.stop)
        ttl = patch.object(launcher, "TTL", 0.0)
        ttl.start()
        self.addCleanup(ttl.stop)
        self.root = self.home / ".claude/projects/project"
        self.root.mkdir(parents=True)
        self.path = self.root / f"{ID}.jsonl"
        self.row = session_record(parent_id=ID, host="Claude")

    def record(self, name: str) -> str:
        return json.dumps({"type": "custom-title", "customTitle": name, "sessionId": ID}) + "\n"

    def test_last_matching_title_and_rename_cache(self):
        self.path.write_text(self.record("first") + self.record("exact title") + 'bad\n{"type":"message","text":"secret"}\n')
        self.assertEqual(launcher.launcher_name(self.row), "exact title")
        old = self.path.stat()
        self.path.write_text(self.record("other title"))
        os.utime(self.path, ns=(old.st_atime_ns, old.st_mtime_ns + 1))
        self.assertEqual(launcher.launcher_name(self.row), "other title")
        self.path.write_text(self.record("same length"))
        os.utime(self.path, ns=(old.st_atime_ns, old.st_mtime_ns + 2))
        self.assertEqual(launcher.launcher_name(self.row), "same length")

    def test_tail_only_no_title_and_malformed(self):
        self.path.write_bytes((self.record("outside tail") + "x" * (2 * (512 * 1024)) + "\n").encode())
        original = Path.open
        reads = []

        class Bounded:
            def __enter__(inner):
                inner.stream = original(self.path, "rb")
                return inner

            def __exit__(inner, *args: object):
                inner.stream.close()

            def seek(inner, offset: int, whence: int = 0):
                if not whence:
                    self.assertGreaterEqual(offset, self.path.stat().st_size - (512 * 1024))
                return inner.stream.seek(offset, whence)

            def readline(inner, limit: int):
                reads.append(limit)
                return inner.stream.readline(limit)

            def read(inner, limit: int):
                reads.append(limit)
                return inner.stream.read(limit)

        with patch.object(Path, "open", return_value=Bounded()):
            self.assertIsNone(launcher.launcher_name(self.row))
        self.assertTrue(reads)
        self.assertTrue(all(0 < limit <= (512 * 1024) for limit in reads))
        with original(self.path, "ab") as stream:
            stream.write((self.record("tail title") + "\xff\n" + self.record("winner") + '{"torn":').encode())
        self.assertEqual(launcher.launcher_name(self.row), "winner")

    def test_invalid_ids_and_escaping_symlinks(self):
        outside = self.home / "outside"
        outside.write_text(self.record("secret"))
        self.path.symlink_to(outside)
        self.assertIsNone(launcher.launcher_name(self.row))
        for invalid in ("../outside", "*", "1234", ID + "/../x"):
            self.assertIsNone(launcher.launcher_name(session_record(parent_id=invalid, host="Claude")))
        self.assertIsNone(launcher.launcher_name(session_record(parent_id=ID, host="Unknown")))

    def test_missing_transcript_is_rediscovered_and_deleted_path_is_forgotten(self):
        self.assertIsNone(launcher.launcher_name(self.row))
        self.path.write_text(self.record("created later"))
        self.assertEqual(launcher.launcher_name(self.row), "created later")
        self.path.unlink()
        self.assertIsNone(launcher.launcher_name(self.row))
        other = self.root.parent / "other"
        other.mkdir()
        (other / self.path.name).write_text(self.record("moved"))
        self.assertEqual(launcher.launcher_name(self.row), "moved")

    def test_codex_index_exact_name(self):
        path = Path(os.environ["CODEX_HOME"]) / "session_index.jsonl"
        path.parent.mkdir()
        path.write_text(json.dumps({"id": ID, "thread_name": "Exact Codex name"}) + "\n")
        self.assertEqual(launcher.launcher_name(session_record(parent_id=ID, host="Codex")), "Exact Codex name")


class TitleCache(unittest.TestCase):
    def test_title_is_read_once_per_window(self):
        row = session_record(host="Claude", parent_id="cache-test")
        launcher._seen.clear()
        with patch.object(launcher, "conversation", return_value=None) as read:
            self.assertIsNone(launcher.launcher_name(row))
            self.assertIsNone(launcher.launcher_name(row))
        self.assertEqual(read.call_count, 1)
