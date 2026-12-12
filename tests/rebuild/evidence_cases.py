"""Socket-free evidence, retention and inert page rendering against the locked dependency API."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
from any_agent import events

from delegate import evidence, panel
from delegate.registry import Registry, Request
from delegate.server import Server, describe, recent
from delegate.worker import ActivitySink, execute

NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}
HOSTILE = '</script><img src=x onerror="alert(1)"> &'


def command(text="make", reason="failed", code=1, **extra):
    return {"k": "command", "s": "finished", "t": text, "reason": reason, "x": code, **extra}


class Evidence(unittest.TestCase):
    def setUp(self):
        self.node = shutil.which("node")
        self.node_env = dict(os.environ)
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
        self.registry = Registry()
        self.directory = self.registry.create(Request("claude", "model", "high", str(self.home), str(brief), exe="/fixture/claude"))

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

    def test_panel_passes_output_and_semantics_and_full_answer_beyond_window(self):
        answer = (HOSTILE + "answer\n") * 1000
        self.registry.finish(self.directory, {"state": "done", "summary": {"text": answer}})
        items = [command("rg x", out=HOSTILE, out_cut=True, id="match"),
                 command("make", reason="denied", out="failed", id="failure")]
        (self.directory / "activity.jsonl").write_text("old\n" * 9000 + "\n".join(map(json.dumps, items)) + "\n")
        row = self.registry.status(self.directory.name)
        records = panel.tail(row)
        self.assertEqual(records[-1]["t"], answer)
        match = next(i for i in records if i.get("id") == "match")
        self.assertEqual(match["out"], HOSTILE)
        self.assertTrue(match["out_cut"])
        self.assertEqual(match["reason"], "failed")
        self.assertEqual(match["result"], "no match")
        fragment = panel.snapshot(self.registry)
        self.assertNotIn("<img", fragment)
        found = re.search(r'id="snapshot">(.*?)</script>', fragment)
        assert found is not None
        data = json.loads(found[1])
        self.assertEqual(data["rows"][0]["activity"][-1]["t"], answer)
        # A single long message can consume the entire byte window; summary still supplies the whole answer.
        (self.directory / "activity.jsonl").write_text(json.dumps({"k": "message", "t": answer}) + "\n")
        self.assertEqual(panel.tail(row), [{"k": "message", "s": "finished", "t": answer}])
        (self.directory / "activity.jsonl").unlink()
        self.assertEqual(panel.tail(row)[0]["t"], answer)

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
                for scope, first, omitted in (("this", "0", 6), ("all", "other", 7)):
                    result = server.call("sessions", {"scope": scope})
                    text = result["content"][0]["text"]
                    self.assertIn(f"Sessions: {first} done", text)
                    self.assertIn(f"{omitted} older not shown", text)
                    self.assertEqual(len(result["_meta"]["delegate/files"]), 40)
                    self.assertNotIn("old done", text)
                    self.assertNotIn("40 done", text)
                    self.assertEqual(result["_meta"]["delegate/files"][0]["session"], first)
                with patch.object(server.registry, "list", return_value=[old]):
                    self.assertIn("No sessions · 1 older not shown", server.perform("sessions", {})[1])

    def test_page_renders_failed_benign_empty_and_full_copy_inertly(self):
        if not self.node:
            self.skipTest("node unavailable")
        answer = HOSTILE + "answer " * 4000
        issues = ["sandbox denial " + HOSTILE]
        self.registry.finish(self.directory, {"state": "done", "problems": issues,
                                             "summary": {"text": answer, "res": {"tokens": {"in": 3400000, "out": 44000}}}})
        items = [command("make", reason="denied", out=HOSTILE, out_cut=True, id="bad"),
                 command("rg x", out="", id="benign"), command("true", reason="ok", code=0, out="success", id="ok"),
                 command("mystery", reason=None, code=None, id="unknown")]
        (self.directory / "activity.jsonl").write_text("\n".join(map(json.dumps, items)) + "\n")
        fragment = panel.snapshot(self.registry)
        self.assertIn('title="sandbox denial &lt;/script&gt;', fragment)
        self.assertNotIn("<img", fragment)
        self.assertIn("3.4M in / 44k out", fragment)
        found = re.search(r'id="snapshot">(.*?)</script>', fragment)
        scripts = re.search(r"<script>(.*?)</script>", panel.TEMPLATE, re.S)
        assert found is not None and scripts is not None
        data, script = found[1], scripts[1]
        fixture = Path(__file__).with_name("panel_dom.js").read_text()
        code = fixture.replace("/*DATA*/", data) + script + "\nconsole.log(JSON.stringify({session:nodes.session,sidebar}));\n"
        file = self.home / "render.js"
        file.write_text(code)
        run = subprocess.run([self.node, str(file)], env=self.node_env, capture_output=True, text=True, timeout=10, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        rendered = json.loads(run.stdout)
        tree = rendered["session"]
        self.assertTrue(rendered["sidebar"]["textContent"].startswith("done with problems · claude/model · 3.4M in / 44k out"))
        self.assertEqual(rendered["sidebar"]["style"]["color"], "var(--warn)")

        def descendants(node):
            if not isinstance(node, dict):
                return
            yield node
            for child in node.get("children", []):
                yield from descendants(child)

        nodes = list(descendants(tree))
        cards = [n for n in nodes if n.get("tag") == "details"]
        self.assertEqual([c["open"] for c in cards], [True, False, False, False])
        self.assertEqual([c["children"][0]["children"][0]["textContent"] for c in cards], ["❌", "•", "✔️", "•"])
        self.assertEqual(cards[0]["children"][2]["textContent"], HOSTILE)
        self.assertIn("cut:", cards[0]["children"][3]["textContent"])
        self.assertEqual(cards[1]["children"][0]["children"][1]["textContent"], "no match")
        self.assertEqual(cards[2]["children"][2]["textContent"], "success")
        self.assertEqual(cards[3]["children"][2]["textContent"], "no output recorded")
        self.assertTrue(any(n.get("textContent") == "done with problems" and n.get("className") == "pill warn" for n in nodes))
        self.assertTrue(any(n.get("textContent") == issues[0] for n in nodes))
        self.assertTrue(any(n.get("textContent") == "3.4M in / 44k out" for n in nodes))
        self.assertTrue(any(n.get("dataset", {}).get("copy") == answer for n in nodes))
        self.assertFalse(any(n.get("tag") == "img" for n in nodes))
