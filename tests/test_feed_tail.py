"""The pane tail shares console parsing and redaction, with a bounded read."""

import io
import json
import shlex
import unittest
from pathlib import Path
from typing import BinaryIO, cast
from unittest.mock import patch

import hermetic  # noqa: F401
from sessions import session_record

from delegate import console, feed
from delegate.__main__ import main
from delegate.activity import command_text
from delegate.records import Record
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

    def test_command_display_is_shared_by_current_tail_and_console_without_rewriting_evidence(self):
        path = self.record("running")
        raw = Registry("owner").status("tail-session", observe=False)
        command = "python3 -c 'print(42)'"
        sandbox = "sandbox-exec -p '(version 1)(allow default)(deny network-outbound)(allow network-outbound ...)' "
        script = "python3 - <<'PY'\nimport json\nfrom pathlib import Path\n\n# comment\nprint(json.dumps({'ok': True}))\nPY"
        cases = [
            (sandbox + command, command),
            ("/usr/bin/" + sandbox + "-- /bin/zsh -lc " + shlex.quote(command), command),
            ("bash -lc " + shlex.quote(sandbox + command), command),
            ("sh -c " + shlex.quote(command), command),
            (sandbox + script, "python3 inline script · print(json.dumps({'ok': True}))"),
            ("zsh -lc " + shlex.quote(script), "python3 inline script · print(json.dumps({'ok': True}))"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                event: Record = {"k": "command", "id": "cmd", "s": "running", "at": 121, "t": text}
                stored = json.dumps(event) + "\n"
                path.write_text(stored)
                console.activity_summary.cache_clear()
                self.assertEqual(console.activity_item(event)["t"], expected)
                self.assertEqual(feed.row(raw, 125)["current"], expected)
                self.assertEqual(feed.tail("tail-session")[0]["text"], expected)
                self.assertEqual(path.read_text(), stored)
                self.assertEqual(command_text(expected), expected)
        long = "python3 - <<PY\nimport json\n" + "print(" + "x" * 100 + ")\nPY"
        self.assertEqual(command_text(long), "python3 inline script · " + ("print(" + "x" * 100)[:79] + "…")
        for text in ("bash -lc 'unterminated", "env bash -lc 'echo hi'", "sh -c 'echo $1' name arg"):
            self.assertEqual(command_text(text), text)
        self.assertEqual(command_text("python3 - <<PY\nimport json\nPY\necho later"), "python3 inline script")

    def test_historical_wrappers_and_command_kinds(self):
        path = self.record("running")
        profile = "sandbox-exec -p '(version 1)(allow default)(deny network-outbound)(allow network-outbound ...)' "
        cases = [
            ("❌ sandbox-exec -p '(version 1)(allow default)(deny network-outbound)(allow network-outbound…", "sandbox command", "error"),
            ("pane_test_config=$(mktemp -d /tmp/pane-clean-test.XXXXXX) sandbox-exec -p '(version 1)(al…", "sandbox command", "command"),
            ("VAR=value " + profile + "bd update task --title 'edit pane'", "bd update task --title 'edit pane'", "command"),
            (
                "pane_test_config=$(mktemp -d /tmp/pane-clean-test.XXXXXX); " + profile + "python3 -c 'print(42)'",
                "python3 -c 'print(42)'",
                "command",
            ),
            (profile + "python3 - <<PY\nimport json\nwrite = 'edit patch'\nPY", "python3 inline script · write = 'edit patch'", "command"),
            ("apply_patch <<PATCH\nedit file\nPATCH", "apply_patch <<PATCH\nedit file\nPATCH", "edit"),
        ]
        for text, expected, kind in cases:
            with self.subTest(text=text):
                event: Record = {"k": "command", "id": "cmd", "s": "running", "t": text, "at": 121}
                if kind == "error":
                    event.update(s="failed", x=1)
                path.write_text(json.dumps(event) + "\n")
                console.activity_summary.cache_clear()
                current = console.activity_summary(path, console.stamp(path))["current"] if kind != "error" else None
                if current:
                    self.assertEqual(current["text"], expected)
                item = feed.tail("tail-session")[0]
                self.assertEqual(item["kind"], kind)
                self.assertEqual(item["text"], " ".join(expected.splitlines()))
        self.assertEqual(command_text("sandbox-exec -p 'unterminated"), "sandbox command")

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
