"""Synthetic regressions for activity privacy and fresh/resumed vendor launches."""

import json
import os
import tempfile
import unittest
import uuid
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.command import CommandReason
from any_agent.events import Cmd, CmdEnd
from sessions import session_record

from delegate import console, evidence, harnesses, policy, worker
from delegate.activity import redact
from delegate.registry import Registry, Request


class Hardening(unittest.TestCase):
    def test_inline_secrets_and_ordinary_values(self):
        samples = (
            ("KEY=synthetic-value command", "KEY=[REDACTED] command"),
            ("KEY={synthetic,value} command", "KEY=[REDACTED] command"),
            ("API_KEY='synthetic unfinished value", "API_KEY=[REDACTED]"),
            ('API_KEY="synthetic unfinished value', "API_KEY=[REDACTED]"),
            ("API_KEY='synthetic value' run", "API_KEY=[REDACTED] run"),
            ('SERVICE_TOKEN="synthetic value" run', "SERVICE_TOKEN=[REDACTED] run"),
            ("curl --token synthetic-value --limit 1", "curl --token [REDACTED] --limit 1"),
            ("curl --api-key=synthetic-value", "curl --api-key=[REDACTED]"),
            ("curl -H 'Authorization: Bearer synthetic-value'", "curl -H 'Authorization: Bearer [REDACTED]'"),
            ('{"token": "synthetic value"}', '{"token": [REDACTED]}'),
            ("echo hf_" + "A" * 30 + " sk-proj-" + "B" * 30, "echo [REDACTED] [REDACTED]"),
        )
        for raw, expected in samples:
            with self.subTest(raw=raw):
                self.assertEqual(redact(raw), expected)
                self.assertEqual(redact(expected), expected)
        ordinary = "VAR=1 MONKEY=banana PATH=/bin tokenizer=fast --limit 1 --keynote talk hf_short sk-short"
        ordinary += " " + "ordinary_" * 40 + "name=1"
        self.assertEqual(redact(ordinary), ordinary)

    def test_activity_persistence_and_existing_console_records(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DELEGATE_DATA_DIR=str(Path(tmp) / "data")):
            root = Path(tmp)
            brief = root / "brief"
            brief.write_text("test")
            registry = Registry("synthetic-parent")
            directory = registry.create(Request("codex", "", "", tmp, str(brief)))
            sink = worker.ActivitySink(registry, directory, "attempt", 10000)
            command = "KEY=synthetic-value curl --token synthetic-flag"
            sink.feed(Cmd(id="a", text=command))
            sink.feed(CmdEnd(id="a", text=command, exit=0, out="Authorization: Bearer synthetic-output"))
            stored = sink.path.read_text()
            for secret in ("synthetic-value", "synthetic-flag", "synthetic-output"):
                self.assertNotIn(secret, stored)
            self.assertFalse(sink.errors)
            self.assertEqual(len(registry.activity(directory.name)), 2)
            # Simulate legacy storage, without ever opening the owner's registry.
            sink.path.write_text(json.dumps({"k": "command", "s": "finished", "at": 1, "t": command}) + "\n")
            displayed, offset = console.activity(sink.path)
            self.assertEqual(displayed[0]["t"], "KEY=[REDACTED] curl --token [REDACTED]")
            self.assertEqual(offset, 1)
            self.assertNotIn("synthetic-value", json.dumps(registry.activity(directory.name)))

    def test_redaction_precedes_truncation_and_retains_raw_classification(self):
        brief = Path.home() / "brief"
        brief.write_text("test")
        registry = Registry("synthetic-parent")
        directory = registry.create(Request("codex", "", "", str(Path.home()), str(brief)))
        sink = worker.ActivitySink(registry, directory, "attempt", 10000)
        huge_secret = "SYNTHETIC" * 300
        sink.feed(Cmd(id="a", text="API_KEY=" + huge_secret))
        sink.feed(CmdEnd(id="a", text="echo result", exit=1, out="TOKEN=" + huge_secret))
        sink.feed(CmdEnd(id="b", text="echo result", exit=1, out="TOKEN='No module named synthetic'"))
        stored = sink.path.read_text()
        self.assertNotIn("SYNTHETIC", stored)
        self.assertNotIn("No module named synthetic", stored)
        commands = evidence.finished_commands(registry.activity(directory.name))
        self.assertEqual(commands[-1].reason, CommandReason.MISSING_MODULE)
        self.assertFalse(sink.errors)

    def test_claude_fresh_uuid_and_unchanged_resume_reference(self):
        attempt = uuid.uuid4().hex
        state = session_record(attempt_id=attempt)
        request = Request("claude", "", "", str(Path.home()), "/saved/brief.txt")
        for resume in (None, "original-vendor-reference"):
            harness = harnesses.ADAPTERS["claude"].make({})
            self.addCleanup(harness.cleanup)
            with patch.object(harness, "launch_spec", wraps=harness.launch_spec) as launch:
                spec = worker.launch_spec(harness, replace(request, resume=resume), state, {}, "claude", "task")
            self.assertEqual(launch.call_args.args[0].session, attempt)
            self.assertEqual(launch.call_args.args[0].system, policy.brief_instruction(request.brief))
            if resume:
                self.assertNotIn("--session-id", spec.argv)
                self.assertEqual(spec.argv[spec.argv.index("--resume") + 1], resume)
            else:
                value = spec.argv[spec.argv.index("--session-id") + 1]
                self.assertEqual(value, str(uuid.UUID(attempt)))
            self.assertEqual(state["liveness"]["attempt_id"], attempt)

    def test_codex_compaction_and_brief_pin_on_fresh_and_resume(self):
        request = Request("codex", "", "", str(Path.home()), "/saved original/brief.txt")
        for resume in (None, "saved-ref"):
            harness = harnesses.ADAPTERS["codex"].make({})
            self.addCleanup(harness.cleanup)
            spec = worker.launch_spec(harness, replace(request, resume=resume), session_record(attempt_id="a"), {}, "codex", "task")
            setting = spec.argv.index("model_auto_compact_token_limit=250000")
            self.assertEqual(spec.argv[setting - 1], "-c")
            self.assertFalse(any("model_context_window" in arg for arg in spec.argv))
            pin = next(arg for arg in spec.argv if arg.startswith("developer_instructions="))
            self.assertIn("after any context compaction", pin.lower())
            self.assertIn("/saved original/brief.txt", pin)
            self.assertIn("before the final answer", pin)
            self.assertIn("acceptance criteria and WHAT ELSE", pin)

    def test_module_import_diagnostics(self):
        for name in (
            "hermetic",
            "PIL",
            None,
        ):
            item = {"k": "command", "s": "finished", "at": 1, "t": "python -m unittest", "reason": "missing_module", "module": name}
            self.assertEqual(evidence.problems([item]), ["1 of 1 commands failed", "Python module unavailable: " + (name or "unknown")])

    def test_typed_module_and_command_ends_round_trip(self):
        brief = Path.home() / "brief"
        brief.write_text("test")
        registry = Registry("synthetic-parent")
        directory = registry.create(Request("codex", "", "", str(Path.home()), str(brief)))
        sink = worker.ActivitySink(registry, directory, "attempt", 10000)
        command = "python - <<'PY'\n" + "print('padding')\n" * 100 + "raise RuntimeError('final fragment')\nPY"
        output = "ModuleNotFoundError: No module named 'hermetic'\n" + "padding\n" * 500
        sink.feed(CmdEnd(id="a", text=command, exit=1, out=output))
        self.assertFalse(sink.errors)
        raw = registry.activity(directory.name)[0]
        item = evidence.finished_commands([raw])[0]
        self.assertEqual(item.module, "hermetic")
        if item.exit_meaning is None:
            self.fail("missing exit meaning")
        self.assertEqual(item.exit_meaning.module, "hermetic")
        self.assertLessEqual(len(item.text), 600)
        self.assertTrue(item.text.startswith("python -"))
        self.assertTrue(item.text.endswith("raise RuntimeError('final fragment')\nPY"))
        if item.output is None:
            self.fail("missing output tail")
        self.assertNotIn("hermetic", item.output)
        shown = console.activity_item(raw)
        self.assertEqual(shown["module"], "hermetic")
        self.assertEqual(shown["reason"], "missing_module")
        self.assertEqual(evidence.problems([raw])[-1], "Python module unavailable: hermetic")
        raw.update(reason="missing_tool", out="No module named incidental")
        self.assertNotIn("Python module unavailable: incidental", evidence.problems([raw]))
