"""Socket-free evidence and retention tests against the locked dependency API."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
from any_agent import events

from delegate import console, evidence
from delegate.registry import Registry, Request
from delegate.server import Server, describe, recent, session_line
from delegate.worker import ActivitySink, execute

NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}
HOSTILE = '</script><img src=x onerror="alert(1)"> &'


def command(text="make", reason="failed", code=1, **extra):
    return {"k": "command", "s": "finished", "t": text, "reason": reason, "x": code, **extra}


class Evidence(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        env = patch.dict(os.environ, {
            "HOME": str(self.home), "DELEGATE_DATA_DIR": str(self.home / "data"),
            "CLAUDE_CODE_SESSION_ID": "parent", "PATH": str(self.home / "bin"),
            "XDG_CONFIG_HOME": str(self.home / "config"), "CODEX_HOME": str(self.home / "codex"),
            "DELEGATE_NOTIFY": "0",
        }, clear=True)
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

    def test_benign_exit_table_and_only_last_command_word(self):
        for tool, label in evidence.BENIGN.items():
            for text in (f"{tool} x", f"cd 'a b' && {tool} x", f"cat x && {tool} x", f"false; {tool} x",
                         f"cd a && printf x; /usr/bin/{tool} x", f'{tool} "&&"', f'{tool} ";"', f'{tool} --regexp="a && b"',
                         f"{tool} x;", f"{tool};",
                         f"{tool} x; # comment", f"{tool} x # comment && make",
                         f"{tool} \\; x", f"{tool} \\&\\& x"):
                with self.subTest(text=text):
                    self.assertEqual(evidence.command_result(command(text)), label)
                    self.assertEqual(evidence.problems([command(text)]), [])
            for reason in evidence.DIAGNOSTICS:
                self.assertEqual(evidence.command_result(command(f"{tool} x", reason)), reason)
            self.assertEqual(evidence.command_result(command(f"{tool} x", code=2)), "failed")
        for text in ("echo rg", "printf grep", "rg x && make", "grep x; false", "test x && cd a", "rg x | cat", "rg x || false",
                     "rg 'unterminated", "rg x &&", "diffuser a b"):
            with self.subTest(text=text):
                self.assertEqual(evidence.command_result(command(text)), "failed")
        self.assertIsNone(evidence.command_result({"t": "make", "x": 1}))
        self.assertEqual(evidence.problems([command(reason=None)]), [])  # raw status alone is not evidence

    def test_problem_counts_dedup_diagnostics_and_cap(self):
        items = [command("rg x"), command("make", code=0, reason="ok"), command(id="same", s="running"),
                 command(id="same", reason="denied"), command(reason="denied"), command(reason="crashed"),
                 command("python -m playwright", reason="missing_tool", out="No module named 'playwright'"),
                 command(reason="missing_file"), command(reason="network"), {"k": "message", "t": "permission denied"}]
        self.assertEqual(evidence.problems(items), ["6 of 8 commands failed", "sandbox denial", "crash",
                                                   "missing tool: playwright", "missing file"])
        self.assertEqual(evidence.problems([command("playwright test", reason="missing_tool")]),
                         ["1 of 1 commands failed", "missing tool: playwright"])
        self.assertEqual(evidence.problems([command(s="running")]), [])
        for output in ("sh: line 1: playwright: command not found", "zsh: command not found: playwright"):
            self.assertEqual(evidence.problems([command("cd a && something", reason="missing_tool", out=output)]),
                             ["1 of 1 commands failed", "missing tool: playwright"])

    def test_policy_findings_summary_is_unique_ordered_and_capped(self):
        prefix = "command policy findings: "
        self.assertEqual(evidence.problems([], ["awk", "python3", "awk"]), [prefix + "awk, python3"])
        words = ["awk", "python3", "node", "ruby", "perl", "lua", "awk", "go"]
        self.assertEqual(evidence.problems([], words), [prefix + "awk, python3, node, ruby, perl +2 more"])
        self.assertEqual(evidence.problems([command(reason="denied")], words),
                         ["1 of 1 commands failed", "sandbox denial", prefix + "awk, python3, node, ruby, perl +2 more"])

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

        def run(harness, spec, timeout, hooks, **kwargs):
            sink = kwargs["live"]
            sink.feed(events.CmdEnd(id="denied", text="touch private", exit=1, out="Operation not permitted"))
            sink.feed(events.CmdEnd(id="benign", text="cat a && rg x", exit=1, out=""))
            return agent.RunOutcome(summary=agent.Summary(rc=0, text="complete", res={"tokens": tokens, "turns": 4}))

        with patch("delegate.worker.identity", return_value=NATIVE.copy()), patch("delegate.worker.agent.run", side_effect=run):
            execute(self.directory)
        result = self.registry.read(self.directory, "result.json")
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["problems"], ["1 of 2 commands failed", "sandbox denial"])
        row = self.registry.status(self.directory.name)
        self.assertEqual(row["problems"], result["problems"])
        self.assertEqual(row["tokens"], tokens)
        self.assertEqual(row["turns"], 4)
        self.assertIn(" · 3.4M in (92% cached) / 44k out", describe(row))
        self.assertIn(" · problems: 1 of 2 commands failed; sandbox denial", describe(row))
        self.assertNotIn("problems:", describe(row | {"state": "running"}))

    def test_unknown_and_zero_tokens(self):
        for tokens, expected in [({}, ""), ({"in": None, "cached": None, "out": None}, ""),
                                 ({"in": 0, "cached": 0, "out": 0}, " · 0 in / 0 out"),
                                 ({"in": 1000, "out": 2}, " · 1k in / 2 out"),
                                 ({"out": 10}, " · ? in / 10 out"),
                                 ({"in": 1000, "cached": 0}, " · 1k in (0% cached) / ? out")]:
            self.assertEqual(evidence.tokens_text(tokens), expected)
        self.registry.finish(self.directory, {"state": "failed", "summary": {"res": {"tokens": None}}})
        self.assertEqual(self.registry.status(self.directory.name)["tokens"], {"in": None, "cached": None, "out": None})

    def test_policy_failure_detail_reaches_sessions_and_console(self):
        detail = "output redirection or command substitution"
        for reason, label in evidence.STOP_LABELS.items():
            outcome = {"reason": reason, "detail": detail, "source": "ours"}
            self.registry.finish(self.directory, {"state": "failed", "outcome": outcome})
            row = self.registry.status(self.directory.name)
            expected = f"{label}: {detail}"
            self.assertIn(expected, describe(row))
            self.assertEqual(console.Data(self.registry).row(row)["problems"], [expected])

    def test_retention_boundary_order_cap_scope_and_metadata(self):
        now = 2000000
        base = {"state": "done", "harness": "claude", "model": "m", "parent_id": "parent",
                "transcript": {}, "session_dir": "/fixture", "title": "fixture"}
        rows = [base | {"session_id": str(i), "created_at": now - i} for i in range(45)]
        boundary = base | {"session_id": "boundary", "created_at": now - 7 * 86400}
        old = base | {"session_id": "old", "created_at": now - 7 * 86400 - 1}
        other = base | {"session_id": "other", "parent_id": "other_parent", "created_at": now + 1}
        with patch("delegate.server.time.time", return_value=now):
            self.assertEqual(recent([old, boundary]), ([boundary], 1))
            server = Server()
            with (patch.object(server.web, "start"), patch.object(server.registry, "list", return_value=[*reversed(rows), old]),
                  patch.object(server.registry, "list_all", return_value=[*rows, old, other])):
                for scope, first, count in (("this", "0", 10), ("all", "other", 47)):
                    result = server.call("sessions", {"scope": scope})
                    text = result["content"][0]["text"]
                    self.assertIn(f"Sessions:\n{first} done", text)
                    if scope == "this":
                        self.assertIn("+36 older; scope=all for more", text)
                        self.assertNotIn("10 done", text)
                    self.assertEqual("old done" in text, scope == "all")
                    self.assertEqual(len(result["_meta"]["delegate/files"]), count)
                    self.assertEqual(result["_meta"]["delegate/files"][0]["session"], first)
                with patch.object(server.registry, "list", return_value=[old]):
                    self.assertIn("No sessions\n+1 older; scope=all for more", server.perform("sessions", {})[1])

    def test_list_rows_keep_only_compact_diagnostics(self):
        row = self.registry.status(self.directory.name) | {
            "state": "done", "title": "Check\n  output", "actual_model": "resolved",
            "tokens": {"in": 3400000, "out": 44000}, "problems": ["x" * 90, "second problem"],
            "full_answer": "/fixture/result.json", "transcript": {"path": "/fixture/transcript.jsonl"},
        }
        line = session_line(row)
        self.assertEqual(line, f"{self.directory.name[:8]} done resolved · Check output · 3.4M in / 44k out · " + "x" * 60)
        self.assertNotIn("/fixture", line)
        self.assertNotIn("second problem", line)
        failed = row | {"state": "failed", "outcome": {"reason": "read_only", "detail": "long detail"}}
        self.assertEqual(session_line(failed).split(" · ")[-1], "read_only")
        self.assertIn("Commands may already have executed", describe(failed))

    def test_repeated_failures_stay_terse_in_tool_results(self):
        row = self.registry.status(self.directory.name) | {
            "state": "failed", "title": "Review changes", "tokens": {"in": 1000, "out": 200},
            "outcome": {"reason": "read_only", "detail": "detail " * 100}, "problems": ["problem " * 100],
            "full_answer": "/fixture/result.json", "transcript": {"path": "/fixture/transcript.jsonl"},
        }
        rows = [row | {"session_id": f"{i:032x}", "created_at": row["created_at"] - i} for i in range(40)]
        server = Server()
        with (patch.object(server.web, "start"), patch.object(server.registry, "list", return_value=rows),
              patch.object(server.registry, "list_all", return_value=rows)):
            result = server.call("sessions", {})
        self.assertFalse(result["isError"])
        text = result["content"][0]["text"]
        self.assertEqual(text.count("read_only"), 10)
        self.assertEqual(len(text.splitlines()), 12)
        self.assertIn("+30 older; scope=all for more", text)
        self.assertLess(len(text), 1500)
        for excluded in ("Commands may already have executed", "detail", "problem", "/fixture", rows[0]["session_id"]):
            self.assertNotIn(excluded, text)
