"""Task status projection and sanitization, independent of the MCP transport."""

import itertools
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent import events
from sessions import session_record

from delegate import console
from delegate.activity import ActivitySink
from delegate.records import ActivitySummary, Candidate, CurrentActivity, Record, Session, Verification, updated
from delegate.registry import Registry, Request
from delegate.task_status import clean, duration, output_tail, task_message, verb


def candidate(count: int) -> Candidate:
    changes: list[Record] = [{"path": "a"} for _ in range(count)]
    return Candidate(tree="abc", object_format="sha1", captured_at=100, changes=changes, bytes=0, elapsed_ms=0)


class TaskStatus(unittest.TestCase):
    def test_task_messages_cover_states_and_sanitize_titles(self):
        row = session_record(
            session_id="abcdef0123456789",
            title="Poll cost: steps 1,3,4",
            role="think",
            harness="codex",
            model="gpt-6.1-sol",
            state="running",
            created_at=100,
            started_at=100,
            updated_at=110,
            session_dir=str(Path.home()),
        )
        summary = console.ActivitySummary(commands={"total": 3}, last_activity_at=110)
        prefix = "🧠 Poll cost: steps 1,3,4 · "
        cases: list[tuple[Session, str]] = [
            (session_record(state="launching"), "launching · 2m"),
            (session_record(state="queued"), "queued · 2m"),
            (session_record(reason="queued: provider PRIVATE busy (2 of 2)"), "queued, provider busy 2/2 · 2m"),
            ({}, "💭 thinking · 2m"),
            (session_record(phase="verifying"), "verifying · 2m"),
            (session_record(state="verifying"), "verifying · 2m"),
            (session_record(state="unknown"), "unknown · 2m"),
            (session_record(stop_requested=True), "stopping · 2m"),
            (session_record(state="queued", stop_requested=True), "stopping · 2m"),
            (session_record(state="done", ended_at=142), "done · 42s"),
            (session_record(state="stopped", ended_at=142), "cancelled · 42s"),
            (session_record(state="interrupted", ended_at=142), "failed: worker error · 42s"),
            (session_record(state="failed", ended_at=142, outcome={"reason": "rate_limited"}), "failed: rate limited · 42s"),
            (session_record(state="failed", ended_at=142, outcome={"reason": "/private/raw error"}), "failed: worker error · 42s"),
        ]
        for changes, expected in cases:
            with self.subTest(changes=changes), patch("delegate.task_status.is_stuck", return_value=False):
                changed = row.copy()
                changed = updated(changed, **changes)
                self.assertEqual(
                    task_message(changed, summary, 220),
                    ({"💭": "▶", "done": "✅", "cancelled": "⏹", "failed:": "❌", "stopping": "⏹"}.get(expected.split()[0], "⏳"))
                    + " "
                    + prefix
                    + expected
                    + " · 3 cmds · sol",
                )
        with patch("delegate.task_status.is_stuck", return_value=True):
            self.assertEqual(task_message(row, summary, 710), "⚠️ " + prefix + "quiet 10m · 10m · 3 cmds · sol")
        for title, expected in (
            ("  Hello\n\tworld\x00\x1b\u202e  ", "Hello world"),
            ("x" * 200, "x" * 40),
            ("Hello \x00 world", "Hello world"),
            ("調査 🚀 café", "調査 🚀 café"),
            ("", "abcdef01"),
        ):
            message = task_message(session_record(row, title=title), summary, 220)
            self.assertEqual(message, "▶ 🧠 " + expected + " · 💭 thinking · 2m · 3 cmds · sol")
        self.assertTrue(task_message(session_record(row, actual_model="gpt-6-luna"), summary, 220).endswith(" · luna"))
        long = task_message(session_record(row, title="x" * 200, model="custom-" * 20), summary, 220)
        self.assertLessEqual(len(long), 120)
        self.assertIn("💭 thinking · 2m · 3 cmds · ", long)
        self.assertEqual(
            task_message(session_record(row, state="done", ended_at=142), summary, 9999), "✅ " + prefix + "done · 42s · 3 cmds · sol"
        )

    def fixture(self):
        brief = Path.home() / "input.txt"
        brief.write_text("Fix \x1b[31mstatus\x1b[0m api_key=synthetic-secret\nsecond line")
        registry = Registry("status-test")
        directory = registry.create(Request("codex", "model", "high", str(Path.home()), str(brief), role="think"))
        registry.update(directory, **session_record(state="running", started_at=100))
        return registry, directory

    def test_events_supply_cached_command_and_latest_message_tail(self):
        registry, directory = self.fixture()
        sink = ActivitySink(registry, directory, "one", 100000)
        sink.feed(events.Msg(text="old message"))
        sink.feed(events.Cmd(id="cmd", text="/usr/bin/pytest -q tests/test_task_status.py"))
        sink.feed(events.Msg(text="discard\n\nfirst\n\x1b[32msecond\x1b[0m\napi_key=synthetic-secret\n"))
        path = directory / "activity.jsonl"
        console.activity_summary.cache_clear()
        with patch("delegate.console.complete_records", wraps=console.complete_records) as read:
            summary = console.activity_summary(path, console.stamp(path))
            self.assertEqual(console.activity_summary(path, console.stamp(path)), summary)
            read.assert_called_once()
        row = registry.status(directory.name)
        with patch("delegate.task_status.is_stuck", return_value=False):
            message = task_message(row, summary, 220)
        self.assertIn("🧪 testing: pytest -q tests/test_task_status", message)
        self.assertEqual(message.split(" ┃ ")[1:], ["→ api_key=[REDACTED]"])
        self.assertNotIn("synthetic-secret", message)
        self.assertNotIn("old message", message)
        self.assertEqual(summary["output_tail"], ["first", "second", "api_key=[REDACTED]"])

    def test_terminal_uses_result_tail_and_cancel_excludes_prose(self):
        registry, directory = self.fixture()
        registry.finish(directory, session_record(state="done", summary={"text": "head\nlast one\n\nlast two\nlast three"}))
        row = registry.status(directory.name)
        summary = console.ActivitySummary(output_tail=["stale activity"])
        self.assertEqual(task_message(row, summary, 220).split(" ┃ ")[-1], "→ head")
        for state, stop in (("stopped", False), ("running", True)):
            with self.subTest(state=state):
                cancelled = session_record(row, state=state, stop_requested=stop)
                message = task_message(cancelled, summary, 220)
                self.assertNotIn("→", message)
                self.assertNotIn("last one", message)
                self.assertNotIn("stale activity", message)

    def test_caps_cleaning_urls_and_legacy_rows(self):
        registry, directory = self.fixture()
        row = registry.status(directory.name)
        row = session_record(row, title="T" * 200, model="M" * 200, brief_preview="B" * 200)
        summary = ActivitySummary(
            current=CurrentActivity(kind="command", name="", text="/bin/pytest " + "a" * 200, at=100), output_tail=["x" * 200]
        )
        with patch("delegate.task_status.is_stuck", return_value=False):
            message = task_message(row, summary, 220)
            legacy = row.copy()
            legacy["identity"].pop("brief_preview")
            legacy["result"].pop("answer_preview", None)
            self.assertNotIn("┃", task_message(legacy, {}, 220))
        parts = message.split(" ┃ ")
        self.assertLessEqual(len(message), 300)
        self.assertLessEqual(len(parts[0]), 205)
        self.assertEqual([len(part[2:]) for part in parts[1:]], [90])
        self.assertEqual(clean("\x1b]0;hidden\x07\x1b[31mhello\x1b[0m\x00\u202e https://example.org/a", 80), "hello https://example.org/a")
        self.assertEqual(output_tail("token=\nsynthetic-secret\nhello"), ["token=", "[REDACTED]", "hello"])
        self.assertEqual(output_tail("api_\x1b[31mkey=synthetic-secret"), ["api_key=[REDACTED]"])

    def test_open_activity_and_duration(self):
        row = session_record(
            session_id="abc",
            title="Fix",
            role="build",
            model="gpt-6.1-sol",
            harness="codex",
            state="running",
            created_at=100,
            updated_at=110,
        )
        for text, kind, name, now, expected in (
            ("pytest -q tests/auth", "command", "", 159, "🧪 testing: pytest -q tests/auth"),
            ("pytest -q tests/auth", "command", "", 220, "🧪 testing: pytest -q tests/auth (2m)"),
            ("/usr/bin/sed -n 1p src/auth.py", "command", "", 220, "📖 reading: sed -n 1p src/auth.py (2m)"),
            ("/repo/src/auth.py", "tool", "read", 220, "📖 reading: auth.py (2m)"),
            ("/repo/x", "tool", "Custom", 100, "⚙️ using Custom: x"),
        ):
            summary = ActivitySummary(current=CurrentActivity(kind=kind, name=name, text=text, at=100), last_activity_at=100)
            with self.subTest(text=text, now=now), patch("delegate.task_status.is_stuck", return_value=False):
                self.assertIn(" · " + expected + " · ", task_message(row, summary, now))
            with patch("delegate.task_status.is_stuck", return_value=True):
                self.assertIn("quiet 12m in: ", task_message(row, summary, 820))
        for seconds, expected in ((42, "42s"), (60, "1m"), (3599, "59m"), (3600, "1h00m"), (3900, "1h05m"), (-1, "0s")):
            self.assertEqual(duration(seconds), expected)

    def test_command_verbs_and_real_tool_names(self):
        commands = {
            "testing": [
                "/bin/pytest -q",
                "python -m unittest",
                "jest",
                "vitest",
                "rspec",
                "tox",
                "nox",
                "go test ./...",
                "cargo test",
                "npm run test",
                "pnpm test",
                "yarn check",
                "bun test",
                "dotnet test",
                "just check",
                "make test",
                "uv run test",
                "uv run pytest",
            ],
            "checking": ["uv run ruff check", "eslint .", "mypy .", "pyright", "pyrefly", "tsc", "biome", "clippy", "shellcheck"],
            "editing": ["apply_patch", "sed -i s/a/b/ f", "tee f", "patch", "mv a b", "cp a b", "rm a", "mkdir a", "touch a"],
            "searching": ["rg auth", "grep auth f", "find .", "fd auth", "ag auth", "git grep auth"],
            "reading": [
                "cat f",
                "sed -n 1p f",
                "head f",
                "tail f",
                "nl f",
                "ls",
                "wc f",
                "tree",
                "jq .",
                "stat f",
                "git show",
                "git log",
                "git diff",
                "git status",
                "git blame f",
            ],
            "building": [
                "make",
                "npm install",
                "pnpm install",
                "yarn install",
                "bun install",
                "uv sync",
                "pip install x",
                "cargo build",
                "go build",
                "docker build .",
            ],
            "running": ["python app.py", "", "echo a | cat"],
        }
        for expected, texts in commands.items():
            for text in texts:
                with self.subTest(text=text):
                    self.assertEqual(verb(CurrentActivity(kind="command", name="", text=text, at=100)), expected)
        for expected, names in (
            ("reading", ["read", "Read"]),
            ("editing", ["edit", "write", "multiedit", "apply_patch"]),
            ("searching", ["grep", "glob", "search", "ls"]),
            ("browsing", ["web", "webfetch", "websearch"]),
            ("using Custom", ["Custom"]),
        ):
            for name in names:
                self.assertEqual(verb(CurrentActivity(kind="tool", name=name, text="file", at=100)), expected)

    def test_done_receipt_tokens_and_markdown_first_line(self):
        receipt = Verification(disposition="accepted", candidate=candidate(4))
        row = session_record(
            session_id="abc",
            title="Fix login flake",
            role="build",
            model="gpt-6.1-sol",
            harness="codex",
            state="done",
            created_at=100,
            updated_at=640,
            ended_at=640,
            verification=receipt,
            tokens={"in": 1200000, "out": 18000},
            answer_preview="\n\n# * - > `Root cause: race\nLater line",
        )
        summary = ActivitySummary(commands={"total": 31, "failed": 2}, output_tail=["stale"])
        self.assertEqual(
            task_message(row, summary, 9999),
            "✅ 🔨 Fix login flake · done · 9m · 31 cmds, 2 failed · gate accepted, 4 files · 1.2M in/18k out · sol ┃ → Root cause: race",
        )
        row["result"]["verification"] = receipt | {"disposition": "rejected"}
        self.assertTrue(task_message(row, summary, 9999).startswith("⚠️"))
        self.assertTrue(task_message(session_record(row, role="think"), summary, 9999).startswith("✅ 🧠"))
        self.assertNotIn("gate ", task_message(session_record(row, role="think"), summary, 9999))
        self.assertIn("failed: timed out", task_message(session_record(row, state="failed", outcome={"reason": "hung"}), summary, 9999))

    def test_latest_per_scoped_id_keeps_only_open_activity(self):
        _, directory = self.fixture()
        records = [
            {"k": "command", "id": "one:c", "s": "running", "at": 100, "t": "cat old"},
            {"k": "tool", "id": "one:t", "s": "running", "at": 110, "n": "read", "t": "/repo/file.py"},
            {"k": "command", "id": "one:c", "s": "finished", "at": 100, "d": 20000, "x": 0, "t": "cat old"},
            {"k": "command", "id": "two:c", "s": "running", "at": 130, "t": "pytest"},
            {"k": "command", "id": "two:c", "s": "finished", "at": 130, "d": 1000, "x": 1, "t": "pytest", "reason": "failed"},
            {"k": "waiting", "s": "finished", "at": 150, "t": "waiting for network"},
        ]
        path = directory / "activity.jsonl"
        path.write_text("".join(json.dumps(item) + "\n" for item in records))
        summary = console.activity_summary(path, console.stamp(path))
        self.assertEqual(summary["current"], CurrentActivity(kind="tool", name="read", text="/repo/file.py", at=110))
        self.assertEqual(summary["last_activity_at"], 150)
        self.assertEqual(summary["commands"], {"total": 2, "failed": 1})
        records.append({"k": "tool", "id": "one:t", "s": "finished", "at": 110, "d": 50000, "n": "read", "t": "/repo/file.py"})
        path.write_text("".join(json.dumps(item) + "\n" for item in records))
        self.assertNotIn("current", console.activity_summary(path, console.stamp(path)))

    def test_line_length_property_with_worst_case_inputs(self):
        summary = ActivitySummary(
            commands={"total": 999999, "failed": 999999},
            current=CurrentActivity(kind="command", name="", text="/bin/pytest " + "a" * 500, at=100),
            output_tail=["x" * 500],
            last_activity_at=100,
        )
        for state, role, stuck, length in itertools.product(
            ("queued", "launching", "running", "verifying", "done", "failed", "interrupted", "stopped", "unknown"),
            ("scout", "build", "think", ""),
            (False, True),
            (0, 40, 500),
        ):
            row = session_record(
                session_id="abc",
                state=state,
                role=role,
                title="T" * length,
                brief_preview="B" * 500,
                model="provider/" + "M" * 500,
                harness="codex",
                created_at=100,
                updated_at=10000000,
                answer_preview="\n# " + "A" * 500,
                ended_at=10000000,
                verification={"disposition": "superseded", "candidate": candidate(100)},
                tokens={"in": 999999999, "out": 999999999},
            )
            with (
                self.subTest(state=state, role=role, stuck=stuck, length=length),
                patch("delegate.task_status.is_stuck", return_value=stuck),
            ):
                text = task_message(row, summary, 10000000)
                self.assertLessEqual(len(text), 300)
                self.assertNotIn("\n", text)
