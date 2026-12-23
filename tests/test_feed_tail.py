"""The pane reader pages retained task text and bounded, redacted activity without acknowledging it."""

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
from delegate.feed_reader import ITEM_TEXT, TEXT_PAGE
from delegate.registry import BRIEF_REFERENCE, Registry


class Tail(unittest.TestCase):
    def reader(self, session: str = "tail-session", n: int = 20, before: int | None = None, part: str = "", offset: int = 0):
        return json.loads(json.dumps(feed.tail(session, n, before, part, offset)))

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
            delivered=False,
        )
        raw["result"]["summary"] = {"text": "Final answer\nSecond line\nThird line\nFourth line"}
        for name in ("state.json", "result.json"):
            (directory / name).write_text(json.dumps(raw))
        (directory / "brief.txt").write_text("Initial prompt\nSecond line\nThird line\nFourth line")
        return directory / "activity.jsonl"

    def test_reader_prompt_answer_latest_first_and_command_deduplication(self):
        path = self.record()
        items = [
            {"k": "message", "t": "Planning " + "x" * 140},
            {"k": "command", "t": "echo hello", "id": "cmd", "s": "running"},
            {"k": "command", "t": "echo hello", "id": "cmd", "s": "finished", "x": 0},
            {"k": "tool", "n": "read_file", "t": "src/main.py"},
            {"k": "command", "t": "false API_KEY=synthetic-private-value", "x": 1},
            {"k": "message", "t": "All finished"},
        ]
        path.write_text("".join(json.dumps({"at": i + 100, **item}) + "\n" for i, item in enumerate(items)))
        result = self.reader("tail-session")
        self.assertEqual(result["prompt"]["text"].splitlines()[0], "Initial prompt")
        self.assertEqual(result["answer"]["text"].splitlines()[0], "Final answer")
        found = result["items"]
        self.assertEqual([r["kind"] for r in found], ["message", "error", "tool", "command", "message"])
        self.assertEqual([r["at"] for r in found], [105, 104, 103, 102, 100])
        self.assertEqual(found[-1]["text"], items[0]["t"])
        self.assertNotIn("synthetic-private-value", json.dumps(result))
        self.assertIn("[REDACTED]", found[1]["text"])
        self.assertFalse(Registry("owner").status("tail-session", observe=True)["liveness"]["delivered"])
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(main(["feed", "tail", "--session", "tail-session", "--n", "2"]), 0)
        self.assertEqual(len(json.loads(out.getvalue())["items"]), 2)

    def test_resumed_reader_strips_only_leading_reference_before_paging_and_keeps_saved_brief(self):
        path = self.record()
        request = "🚀 Actual request\n" + "界" * TEXT_PAGE + "\n" + BRIEF_REFERENCE + "quoted in the request"
        saved = BRIEF_REFERENCE + "/retained/prior/brief.txt\r\n" + request
        brief = path.parent / "brief.txt"
        brief.write_text(saved)
        first = self.reader()["prompt"]
        self.assertTrue(first["text"].startswith("🚀 Actual request\n"))
        self.assertEqual(first["next"], TEXT_PAGE)
        rest = self.reader(part="prompt", offset=first["next"])["prompt"]
        self.assertEqual(first["text"] + rest["text"], request)
        self.assertEqual(brief.read_bytes().decode(), saved)
        for untouched in ("Plain request 🚀", "Quoted " + BRIEF_REFERENCE + "inside text"):
            brief.write_text(untouched)
            self.assertEqual(self.reader()["prompt"]["text"], untouched)

    def test_default_and_requested_item_count_never_exceed_twenty_and_cursor_pages_without_gaps(self):
        path = self.record("running")
        path.write_text("".join(json.dumps({"at": i, "k": "message", "t": f"message {i}"}) + "\n" for i in range(65)))
        for n in (20, 20000):
            first = self.reader("tail-session", n)
            self.assertEqual(len(first["items"]), 20)
            self.assertEqual([r["at"] for r in first["items"]], list(range(64, 44, -1)))
        all_items: list[dict[str, object]] = []
        before: int | None = None
        while True:
            page = self.reader("tail-session", before=before)
            all_items.extend(page["items"])
            cursor = page["earlier"]
            if cursor is None:
                break
            self.assertTrue(before is None or cursor < before)
            before = cursor
        self.assertEqual([r["at"] for r in all_items], list(range(64, -1, -1)))
        self.assertEqual(len({r["id"] for r in all_items}), 65)
        # An append cannot move an already-issued byte cursor.
        first = self.reader("tail-session")
        with path.open("a") as stream:
            stream.write(json.dumps({"at": 100, "k": "message", "t": "new"}) + "\n")
        next_page = self.reader("tail-session", before=first["earlier"])
        self.assertEqual(next_page["items"][0]["at"], 44)

    def test_long_unicode_output_is_bounded_below_process_cap_and_never_becomes_empty(self):
        path = self.record()
        text = "界" * (ITEM_TEXT + 900)
        path.write_text("".join(json.dumps({"at": i, "k": "message", "t": text}) + "\n" for i in range(100)))
        directory = path.parent
        (directory / "brief.txt").write_text("界" * (TEXT_PAGE * 3))
        raw = json.loads((directory / "result.json").read_text())
        raw["result"]["summary"]["text"] = "界" * (TEXT_PAGE * 3)
        (directory / "result.json").write_text(json.dumps(raw))
        result = self.reader("tail-session", 999999)
        self.assertGreater(len(result["items"]), 0)
        self.assertLessEqual(len(result["items"]), 20)
        self.assertLess(len(json.dumps(result).encode()), 4194304)
        self.assertEqual(len(result["prompt"]["text"]), TEXT_PAGE)
        self.assertTrue(all(r["cut"] and len(r["text"]) == ITEM_TEXT for r in result["items"]))
        self.assertIsNotNone(result["earlier"])
        for part in ("prompt", "answer"):
            chunks = result[part]["text"]
            cursor = result[part]["next"]
            while cursor is not None:
                page = self.reader("tail-session", part=part, offset=cursor)
                chunks += page[part]["text"]
                cursor = page[part]["next"]
                self.assertLess(len(json.dumps(page).encode()), 4194304)
            self.assertEqual(chunks, "界" * (TEXT_PAGE * 3))

    def test_torn_corrupt_missing_and_oversized_logs_preserve_prompt_answer_and_cursor_progress(self):
        path = self.record("running")
        path.write_bytes(b"x" * 2000000 + b'\n{broken}\n{"k":"message","t":"latest","at":123}\n{"k":')
        original = Path.open
        reads: list[int] = []

        class Bounded:
            def __init__(self, source: BinaryIO):
                self.source = source

            def __enter__(self):
                return self

            def __exit__(self, *args: object):
                self.source.close()

            def seek(self, offset: int, whence: int = 0):
                return self.source.seek(offset, whence)

            def read(self, size: int = -1):
                reads.append(size)
                return self.source.read(size)

        def opened(
            file: Path,
            mode: str = "r",
            buffering: int = -1,
            encoding: str | None = None,
            errors: str | None = None,
            newline: str | None = None,
        ):
            source = original(file, mode, buffering, encoding, errors, newline)
            return Bounded(cast(BinaryIO, source)) if file == path else source

        with patch.object(Path, "open", opened):
            result = self.reader("tail-session")
        self.assertEqual(result["items"][0]["text"], "latest")
        self.assertTrue(all(0 <= size <= 1048576 for size in reads))
        before = result["earlier"]
        earlier = self.reader("tail-session", before=before)
        self.assertTrue(earlier["earlier"] is None or earlier["earlier"] < before)
        path.unlink()
        self.assertEqual(self.reader("tail-session")["items"], [])
        self.assertIn("Initial prompt", self.reader("tail-session")["prompt"]["text"])
        self.assertEqual(self.reader("missing")["items"], [])
        with patch("delegate.feed.reverse_records", side_effect=PermissionError):
            self.assertIn("Initial prompt", self.reader("tail-session")["prompt"]["text"])

    def test_command_display_uses_shared_sandbox_wrapper_cleanup_and_error_evidence(self):
        path = self.record("running")
        command = "python3 -c 'print(42)'"
        path.write_text(
            json.dumps(
                {
                    "k": "command",
                    "id": "c",
                    "at": 121,
                    "s": "finished",
                    "x": 1,
                    "t": "sandbox-exec -p '(version 1)(allow default)' " + command,
                }
            )
            + "\n"
        )
        result = self.reader("tail-session")["items"][0]
        self.assertEqual(result["text"], command)
        self.assertEqual(result["kind"], "error")

    def test_collection_does_not_select_a_tab_or_create_owner_attention(self):
        self.record()
        row = feed.row(Registry("owner").status("tail-session", observe=True), 125)
        result = json.loads(json.dumps(feed.project([row], [], 125)))
        self.assertNotIn("default_tab", result)
        self.assertEqual(row["section"], "Since you left")
        self.assertIsNone(feed.signal(row)["why"])
        self.assertEqual(result["verdict"]["level"], "clear")

    def test_ordinary_slow_work_stays_live_and_parent_title_is_available(self):
        self.record("running")
        row = feed.row(Registry("owner").status("tail-session", observe=True), 10000)
        row["stuck"] = False
        feed.project([row], [], 10000)
        self.assertEqual(row["section"], "Working")
        parent = {**row, "session_id": "owner", "title": "Issuing session title", "parent_id": "grandparent"}
        feed.project([row, parent], [], 10000)
        self.assertEqual(row["owner_label"], "Issuing session title")
