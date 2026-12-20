"""Socket-free evidence and retention tests against the locked dependency API."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import override
from unittest.mock import patch

import any_agent as agent
from any_agent import events
from sessions import session_record

from delegate import console, evidence, policy, policy_blocks
from delegate.feed import row as feed_row
from delegate.process import invoke
from delegate.records import Outcome, Session
from delegate.registry import Record, Registry, Request
from delegate.server import Server, describe
from delegate.task_status import recent, session_line
from delegate.worker import ActivitySink, execute

NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}
HOSTILE = '</script><img src=x onerror="alert(1)"> &'


def command(text: str = "make", reason: str | None = "failed", code: int = 1, **extra: object) -> Record:
    return {"k": "command", "s": "finished", "at": 0, "t": text, "reason": reason, "x": code, **extra}


class Evidence(unittest.TestCase):
    @override
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        env = patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "DELEGATE_DATA_DIR": str(self.home / "data"),
                "CLAUDE_CODE_SESSION_ID": "parent",
                "PATH": str(self.home / "bin"),
                "XDG_CONFIG_HOME": str(self.home / "config"),
                "CODEX_HOME": str(self.home / "codex"),
                "DELEGATE_NOTIFY": "0",
            },
            clear=True,
        )
        env.start()
        self.addCleanup(env.stop)
        identity = patch("delegate.registry.identity", return_value=NATIVE.copy())
        identity.start()
        self.addCleanup(identity.stop)
        brief = self.home / "brief.txt"
        brief.write_text("fixture")
        project = self.home / "project"
        project.mkdir()
        self.registry = Registry()
        self.directory = self.registry.create(Request("claude", "model", "high", str(project), str(brief), exe="/fixture/claude"))

    def test_recorded_meanings_reach_problems_and_console(self):
        sink = ActivitySink(self.registry, self.directory, "one", 100000)
        cases = [
            ("rg x", 1, "", "no_match"),
            ("diff a b", 1, "", "differs"),
            ("test -f x", 1, "", "false"),
            ("make", 0, "", "ok"),
            ("rg x", 1, "Permission denied", "denied"),
            ("make", 2, "", "failed"),
            ("make", None, None, None),
        ]
        for i, (text, code, output, _reason) in enumerate(cases):
            sink.feed(events.CmdEnd(id=str(i), text=text, exit=code, out=output))
        records = self.registry.activity(self.directory.name)
        self.assertEqual([item.get("reason") for item in records], [case[3] for case in cases])
        self.assertEqual([console.activity_item(item).get("reason") for item in records], [case[3] for case in cases])
        self.assertEqual(evidence.problems(records), ["2 of 7 commands failed", "sandbox denial"])
        # Stored reasons are authoritative, even when the command text suggests a benign exit.
        self.assertEqual(evidence.problems([command("rg x")]), ["1 of 1 commands failed"])
        self.assertEqual(evidence.problems([command(reason=None)]), [])

    def test_fold_keeps_attempt_scopes_idless_commands_and_recorded_fields(self):
        first = command("rg x", "no_match", id="one:cmd", out="tail", out_cut=True, d=17)
        items = [
            first | {"s": "running"},
            first,
            first,
            command(id="two:cmd"),
            command(id="pending", s="running"),
            command(reason=None),
            command(reason=None),
            {"k": "command"},
        ]
        folded = evidence.finished_commands(items)
        self.assertEqual([item.id for item in folded], ["one:cmd", "two:cmd", None, None])
        self.assertEqual((folded[0].output, folded[0].output_truncated, folded[0].duration_ms), ("tail", True, 17))
        meaning = folded[0].exit_meaning
        if meaning is None:
            raise AssertionError
        self.assertEqual(meaning.kind, "benign")
        self.assertEqual(evidence.problems(items), ["1 of 4 commands failed"])

    def test_truncated_command_keeps_full_exit_meaning_across_attempts(self):
        text = "rg " + "x" * 700 + " && make"
        for attempt in ("one", "two"):
            sink = ActivitySink(self.registry, self.directory, attempt, 100000)
            sink.feed(events.Cmd(id="cmd", text=text))
            sink.feed(events.CmdEnd(id="cmd", text=text, exit=1, out=""))
        records = self.registry.activity(self.directory.name)
        self.assertTrue(str(records[1]["t"]).endswith(" && make"))
        self.assertLessEqual(len(str(records[1]["t"])), 600)
        self.assertEqual(records[1]["reason"], "failed")
        self.assertEqual(evidence.problems(records), ["2 of 2 commands failed"])
        summary = console.activity_summary(sink.path, console.stamp(sink.path))
        self.assertEqual(summary["commands"], {"total": 2, "failed": 2})
        self.assertEqual(console.activity_item(records[1])["reason"], "failed")

    def test_problem_counts_dedup_diagnostics_and_cap(self):
        items = [
            command("rg x", "no_match"),
            command("make", code=0, reason="ok"),
            command(id="same", s="running"),
            command(id="same", reason="denied"),
            command(reason="denied"),
            command(reason="crashed"),
            command("python -m playwright", reason="missing_module", module="playwright"),
            command(reason="missing_file"),
            command(reason="network"),
            {"k": "message", "t": "permission denied"},
        ]
        self.assertEqual(
            evidence.problems(items),
            ["6 of 8 commands failed", "sandbox denial", "crash", "Python module unavailable: playwright", "missing file"],
        )
        self.assertEqual(
            evidence.problems([command("playwright test", reason="missing_tool")]), ["1 of 1 commands failed", "missing tool: playwright"]
        )
        self.assertEqual(evidence.problems([command(s="running")]), [])
        for output in ("sh: line 1: playwright: command not found", "zsh: command not found: playwright"):
            self.assertEqual(
                evidence.problems([command("cd a && something", reason="missing_tool", out=output)]),
                ["1 of 1 commands failed", "missing tool: playwright"],
            )

    def test_policy_findings_summary_is_unique_ordered_and_capped(self):
        prefix = "command policy findings: "
        self.assertEqual(evidence.problems([], ["awk", "python3", "awk"]), [prefix + "awk, python3"])
        words = ["awk", "python3", "node", "ruby", "perl", "lua", "awk", "go"]
        self.assertEqual(evidence.problems([], words), [prefix + "awk, python3, node, ruby, perl +2 more"])
        self.assertEqual(
            evidence.problems([command(reason="denied")], words),
            ["1 of 1 commands failed", "sandbox denial", prefix + "awk, python3, node, ruby, perl +2 more"],
        )

    def test_activity_output_tail_reason_full_diagnostic_and_byte_cap(self):
        sink = ActivitySink(self.registry, self.directory, "one", 100000)
        output = "Permission denied\n" + "中" * 1600 + HOSTILE
        sink.feed(events.Cmd(id="cmd", text="rg private"))
        sink.feed(events.CmdEnd(id="cmd", text="rg private", exit=1, out=output))
        sink.feed(events.CmdEnd(id="empty", text="true", exit=0, out=""))
        sink.feed(events.CmdEnd(id="unknown", text="true", exit=None, out=None))
        records = self.registry.activity(self.directory.name)
        self.assertEqual(records[1]["out"], output[-1500:])
        self.assertTrue(records[1]["out_cut"])
        self.assertEqual(records[1]["reason"], "denied")  # classified before output was cut
        self.assertEqual(evidence.problems(records), ["1 of 3 commands failed", "sandbox denial"])
        self.assertEqual(console.activity_item(records[1])["reason"], "denied")
        self.assertEqual(records[2]["out"], "")
        self.assertNotIn("out", records[3])
        self.assertNotIn("reason", records[3])
        size = sink.path.stat().st_size
        sink.cap = sink.size
        sink.feed(events.CmdEnd(id="over", text="make", exit=2, out="failed"))
        self.assertTrue(sink.capped)
        self.assertEqual(sink.path.stat().st_size, size)

    def test_execute_keeps_done_and_persists_problems_tokens_and_turns(self):
        tokens = {"in": 3400000, "cached": 3128000, "out": 44000}

        def run(
            harness: agent.Harness, spec: agent.LaunchSpec, timeout: float, hooks: agent.RunHooks, *, live: ActivitySink, **kwargs: object
        ):
            sink = live
            sink.feed(events.CmdEnd(id="denied", text="touch private", exit=1, out="Operation not permitted"))
            sink.feed(events.CmdEnd(id="benign", text="cat a && rg x", exit=1, out=""))
            return agent.RunOutcome(summary=agent.Summary(rc=0, text="complete", res={"tokens": tokens, "turns": 4}))

        with patch("delegate.worker.identity", return_value=NATIVE.copy()), patch("delegate.worker.agent.run", side_effect=run):
            execute(self.directory)
        result = self.registry.read(self.directory, "result.json")
        self.assertEqual(result["liveness"]["state"], "done")
        self.assertEqual(result["result"]["problems"], ["1 of 2 commands failed", "sandbox denial"])
        row = self.registry.status(self.directory.name)
        self.assertEqual(row["result"]["problems"], result["result"]["problems"])
        self.assertEqual(row["usage"]["tokens"], tokens)
        self.assertEqual(row["result"]["turns"], 4)
        self.assertEqual((result["usage"]["accounting"]["commands"], result["usage"]["accounting"]["commands_failed"]), (2, 1))
        self.assertEqual((row["usage"]["accounting"]["commands"], row["usage"]["accounting"]["commands_failed"]), (2, 1))

        self.assertEqual(feed_row(row, 0)["commands"], {"total": 2, "failed": 1})
        self.assertIn(" · 272k fresh + 3.1M cached in / 44k out", describe(row))
        self.assertIn(" · problems: 1 of 2 commands failed; sandbox denial", describe(row))
        self.assertNotIn("problems:", describe(session_record(row, state="running")))

    def test_unknown_and_zero_tokens(self):
        cases: list[tuple[dict[str, int | None], str]] = [
            ({}, ""),
            ({"in": None, "cached": None, "out": None}, ""),
            ({"in": 0, "cached": 0, "out": 0}, " · 0 fresh + 0 cached in / 0 out"),
            ({"in": 1000, "out": 2}, " · 1k in / 2 out"),
            ({"out": 10}, " · ? in / 10 out"),
            ({"in": 1000, "cached": 0}, " · 1k fresh + 0 cached in / ? out"),
            ({"in": 1000, "cached": 400, "out": 90, "reasoning": 60}, " · 600 fresh + 400 cached in / 30 out + 60 reasoning"),
        ]
        for tokens, expected in cases:
            self.assertEqual(evidence.tokens_text(tokens), expected)
        self.registry.finish(self.directory, session_record(state="failed", summary={"res": {"tokens": None}}))
        self.assertEqual(self.registry.status(self.directory.name)["usage"]["tokens"], {"in": None, "cached": None, "out": None})

    def test_hook_receipts_reach_sessions_and_tasks_with_fake_agent(self):
        cases: list[tuple[bool, bool, bool, list[str]]] = [
            (True, False, True, ["1 blocked by policy (rm file)"]),
            (False, True, True, ["1 of 2 commands failed"]),
            (True, True, True, ["1 blocked by policy (rm file)", "1 of 2 commands failed"]),
            (False, False, True, []),
            (True, False, False, ["1 blocked by policy (rm file)", "1 of 2 commands failed"]),
        ]
        for blocked, failed, matched, expected in cases:
            with self.subTest(blocked=blocked, failed=failed, matched=matched):
                request = self.registry.request(self.directory)
                directory = self.registry.create(request)

                def run(
                    harness: agent.Harness,
                    spec: agent.LaunchSpec,
                    timeout: float,
                    hooks: agent.RunHooks,
                    *,
                    live: ActivitySink,
                    blocked: bool = blocked,
                    matched: bool = matched,
                    failed: bool = failed,
                    **kwargs: object,
                ):
                    if blocked:
                        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "rm file"}}
                        if matched:
                            payload["tool_use_id"] = "refused"
                        result = invoke(
                            subprocess.run,
                            [sys.executable, policy.__file__, "--read-only"],
                            input=json.dumps(payload),
                            text=True,
                            capture_output=True,
                            env=spec.env,
                            check=False,
                        )
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
                        live.feed(events.CmdEnd(id="refused", text="rm file", exit=1, out=result.stderr))
                    live.feed(events.CmdEnd(id="ok", text="true", exit=0))
                    if failed:
                        live.feed(events.CmdEnd(id="check", text="make", exit=2))
                    return agent.RunOutcome(summary=agent.Summary(rc=0, text="complete"))

                with patch("delegate.worker.identity", return_value=NATIVE.copy()), patch("delegate.worker.agent.run", side_effect=run):
                    execute(directory)
                row = self.registry.status(directory.name)
                self.assertEqual(row["result"]["problems"], expected)
                self.assertEqual(row["usage"]["accounting"]["commands"], 1 + int(failed) + int(blocked and not matched))
                self.assertEqual(row["usage"]["accounting"]["commands_failed"], int(failed) + int(blocked and not matched))
                self.assertIn(evidence.problems_text(row), describe(row))
                self.assertIn(evidence.problems_text(row), evidence.result_text(row))
                receipts = directory / "policy-blocks.jsonl"
                if blocked:
                    self.assertEqual(receipts.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(len(policy_blocks.read(receipts)), 1)

    def test_policy_failure_detail_reaches_sessions_and_console(self):
        detail = "output redirection or command substitution"
        for reason, label in evidence.STOP_LABELS.items():
            outcome: Outcome = {"reason": reason, "detail": detail, "source": "ours"}
            self.registry.finish(self.directory, session_record(state="failed", outcome=outcome))
            row = self.registry.status(self.directory.name)
            expected = f"{label}: {detail}"
            self.assertIn(expected, describe(row))
            self.assertEqual(console.Data(self.registry).row(row)["problems"], [expected])

    def test_retention_boundary_order_cap_scope_and_metadata(self):
        now = 2000000
        base: Session = session_record(
            state="done",
            delivered=True,
            harness="claude",
            model="m",
            parent_id="parent",
            transcript={},
            session_dir="/fixture",
            title="fixture",
        )
        rows = [session_record(base, session_id=str(i), created_at=now - i) for i in range(45)]
        boundary = session_record(base, session_id="boundary", created_at=now - 7 * 86400)
        old = session_record(base, session_id="old", created_at=now - 7 * 86400 - 1)
        other = session_record(base, session_id="other", parent_id="other_parent", created_at=now + 1)
        with patch("delegate.task_status.time.time", return_value=now):
            self.assertEqual(recent([old, boundary]), ([boundary], 1))
            server = Server()
            with (
                patch.object(server.web, "start"),
                patch.object(server.registry, "list", return_value=[*reversed(rows), old]),
                patch.object(server.registry, "list_all", return_value=[*rows, old, other]),
            ):
                for scope, first, count in (("this", "0", 10), ("all", "other", 47)):
                    result = server.call("list", {"scope": scope})
                    text = result["content"][0]["text"]
                    self.assertIn(f"Sessions:\n{first} done", text)
                    if scope == "this":
                        self.assertIn("+36 older; scope=all for more", text)
                        self.assertNotIn("10 done", text)
                    self.assertEqual("old done" in text, scope == "all")
                    self.assertEqual(len(result["_meta"]["delegate/files"]), count)
                    self.assertEqual(result["_meta"]["delegate/files"][0]["session"], first)
                self.assertIn("No sessions\n+1 older; scope=all for more", server.list({}, [old])[1])

    def test_list_rows_keep_only_compact_diagnostics(self):
        row = session_record(
            self.registry.status(self.directory.name),
            state="done",
            title="Check\n  output",
            sandbox="read-only",
            actual_model="resolved",
            tokens={"in": 3400000, "out": 44000},
            problems=["x" * 90, "second problem"],
            full_answer="/fixture/result.json",
            transcript={"path": "/fixture/transcript.jsonl"},
        )
        line = session_line(row)
        self.assertEqual(
            line,
            f"{self.directory.name[:8]} done resolved · Check output · 3.4M in / 44k out · sandbox: read-only · outstanding · " + "x" * 60,
        )
        self.assertNotIn("/fixture", line)
        self.assertNotIn("second problem", line)
        failed = session_record(row, state="failed", outcome={"reason": "read_only", "detail": "long detail"})
        self.assertEqual(session_line(failed).split(" · ")[-1], "read_only")
        self.assertIn("Commands may already have executed", describe(failed))

    def test_repeated_failures_stay_terse_in_tool_results(self):
        row = session_record(
            self.registry.status(self.directory.name),
            state="failed",
            title="Review changes",
            delivered=True,
            tokens={"in": 1000, "out": 200},
            outcome={"reason": "read_only", "detail": "detail " * 100},
            problems=["problem " * 100],
            full_answer="/fixture/result.json",
            transcript={"path": "/fixture/transcript.jsonl"},
        )
        rows = [session_record(row, session_id=f"{i:032x}", created_at=row["liveness"]["created_at"] - i) for i in range(40)]
        server = Server()
        with (
            patch.object(server.web, "start"),
            patch.object(server.registry, "list", return_value=rows),
            patch.object(server.registry, "list_all", return_value=rows),
        ):
            result = server.call("list", {})
        self.assertFalse(result["isError"])
        text = result["content"][0]["text"]
        self.assertEqual(text.count("read_only"), 10)
        self.assertEqual(len(text.splitlines()), 12)
        self.assertIn("+30 older; scope=all for more", text)
        self.assertLess(len(text), 1500)
        for excluded in ("Commands may already have executed", "detail", "problem", "/fixture", rows[0]["identity"]["session_id"]):
            self.assertNotIn(excluded, text)
