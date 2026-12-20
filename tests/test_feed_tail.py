"""The pane tail shares console parsing and redaction, with a bounded read."""

import io
import json
import unittest
from pathlib import Path
from typing import BinaryIO, cast
from unittest.mock import patch

import hermetic  # noqa: F401
from sessions import session_record

from delegate import feed
from delegate.__main__ import main
from delegate.registry import Registry


class Tail(unittest.TestCase):
    def record(self, state: str = "done"):
        registry = Registry("owner")
        directory = registry.path("tail-session")
        directory.mkdir(parents=True, exist_ok=True)
        raw = session_record(
            session_id=directory.name,
            parent_id="owner",
            session_dir=str(directory),
            state=state,
            harness="codex",
            title="Tail test",
            created_at=100,
            started_at=110,
            ended_at=120 if state == "done" else None,
            delivered=True,
        )
        for name in ("state.json", "result.json"):
            (directory / name).write_text(json.dumps(raw))
        return directory / "activity.jsonl"

    def test_kinds_deduplication_full_text_and_redaction(self):
        path = self.record()
        items = [
            {"k": "message", "t": "Planning " + "x" * 140},
            {"k": "command", "t": "echo hello", "id": "cmd", "s": "running"},
            {"k": "command", "t": "echo hello", "id": "cmd", "s": "finished", "x": 0},
            {"k": "tool", "n": "read_file", "t": "src/main.py"},
            {"k": "tool", "n": "apply_patch", "t": "src/main.py"},
            {"k": "tool", "n": "search", "t": "find_symbol"},
            {"k": "command", "t": "pytest -q"},
            {"k": "command", "t": "false API_KEY=synthetic-private-value", "x": 1},
            {"k": "message", "t": "All finished"},
        ]
        path.write_text("".join(json.dumps({"at": i + 100, "s": "finished", **item}) + "\n" for i, item in enumerate(items)))
        result = feed.tail("tail-session")
        self.assertEqual([r["kind"] for r in result], ["read", "edit", "search", "test", "error", "final"])
        self.assertNotIn("synthetic-private-value", json.dumps(result))
        self.assertIn("[REDACTED]", str(result[-2]["text"]))
        self.assertEqual(len(feed.tail("tail-session", 2)), 2)
        self.assertEqual(
            [r["kind"] for r in feed.tail("tail-session", 8)], ["message", "command", "read", "edit", "search", "test", "error", "final"]
        )
        path.write_text("".join(json.dumps({"at": i, "s": "finished", **item}) + "\n" for i, item in enumerate(items[:3])))
        result = feed.tail("tail-session")
        self.assertEqual([r["kind"] for r in result], ["final", "command"])
        self.assertEqual(result[0]["text"], items[0]["t"])
        self.assertNotIn("…", str(result[0]["text"]))
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(main(["feed", "tail", "--session", "tail-session", "--n", "2"]), 0)
        self.assertEqual(json.loads(out.getvalue()), result)

    def test_bounded_torn_corrupt_missing_and_failures(self):
        path = self.record("running")
        path.write_bytes(b"x" * 90000 + b"\n{broken}\n" + json.dumps({"k": "message", "t": "latest", "at": 123}).encode() + b'\n{"k":')
        original = Path.open
        sizes = []

        class Bounded:
            def __init__(self, stream: BinaryIO):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *args: object):
                self.stream.close()

            def seek(self, offset: int, whence: int = 0):
                return self.stream.seek(offset, whence)

            def read(self, size: int = -1):
                sizes.append(size)
                self_outer.assertEqual(size, 65536)
                return self.stream.read(size)

        self_outer = self

        def opened(
            file: Path,
            mode: str = "r",
            buffering: int = -1,
            encoding: str | None = None,
            errors: str | None = None,
            newline: str | None = None,
        ):
            stream = original(file, mode, buffering, encoding, errors, newline)
            return Bounded(cast(BinaryIO, stream)) if file == path else stream

        with patch.object(Path, "open", opened):
            self.assertEqual(feed.tail("tail-session"), [{"at": 123, "kind": "message", "text": "latest"}])
        self.assertEqual(sizes, [65536])
        path.unlink()
        self.assertEqual(feed.tail("tail-session"), [])
        self.assertEqual(feed.tail("missing"), [])
        for error in (PermissionError, ValueError, TypeError):
            with patch("delegate.console.activity", side_effect=error):
                self.assertEqual(feed.tail("tail-session"), [])

    def test_default_tab_and_acknowledged_result(self):
        self.record()
        raw = Registry("owner").status("tail-session", observe=True)
        row = feed.row(raw, 125)
        self.assertEqual(feed.project([row], [], 125)["default_tab"], "Live")
        row["delivered"] = False
        projected = feed.project([row], [], 125)
        self.assertEqual(projected["default_tab"], "Needs you")
        self.assertEqual(feed.signal(row)["why"], "result not read yet")
        self.assertEqual(feed.project([row], [], 125, ack=frozenset({"tail-session"}))["default_tab"], "Live")
        self.assertEqual(row["section"], "Since you left")
        self.assertEqual(feed.project([row], [], 125, corrupt=["bad"])["default_tab"], "Live")

    def test_ordinary_slow_work_stays_live_and_parent_title_is_available(self):
        self.record("running")
        raw = Registry("owner").status("tail-session", observe=True)
        row = feed.row(raw, 10000)
        row["stuck"] = False
        projected = feed.project([row], [], 10000)
        self.assertEqual(row["section"], "Working")
        self.assertEqual(projected["default_tab"], "Live")
        parent = {**row, "session_id": "owner", "title": "Issuing session title", "parent_id": "grandparent"}
        feed.project([row, parent], [], 10000)
        self.assertEqual(row["owner_label"], "Issuing session title")
