"""Conditional run arguments and compact resumability discovery."""

from dataclasses import asdict, replace
from unittest.mock import patch

import hermetic  # noqa: F401
from rebuild.mcp_cases import MCPFixture
from sessions import session_record


class ToolSurface(MCPFixture):
    def test_run_requires_role_and_brief_or_session(self):
        for args in (dict[str, str](), {"brief": "go"}, {"role": "scout"}):
            with self.subTest(args=args), patch.object(self.server, "launch") as launch:
                result = self.server.call("run", args)
                self.assertTrue(result["isError"])
                self.assertIn("fresh run requires role and brief; use session=ID to resume", result["content"][0]["text"])
                launch.assert_not_called()
        with patch.object(self.server, "launch") as launch:
            result = self.server.call("run", {"session": "12345678", "model": "other"})
            self.assertTrue(result["isError"])
            self.assertIn("model is refused with session", result["content"][0]["text"])
            launch.assert_not_called()

    def test_resume_ignores_metadata_and_uses_saved_values(self):
        scoped, directory = self.create(title="Saved title")
        saved = replace(scoped.request(directory), owner="Saved owner")
        scoped.put(directory, "request.json", asdict(saved))
        args = {
            "session": directory.name,
            "brief": "Continue",
            "role": "build",
            "cwd": "/missing",
            "owner": "Ignored owner",
            "title": "Ignored title",
        }
        with patch("delegate.worker.spawn", side_effect=self.spawn_fixture) as launch:
            result = self.server.call("run", args)
        self.assertFalse(result["isError"], result)
        request = launch.call_args.args[0]
        self.assertEqual((request.cwd, request.owner, request.title), (saved.cwd, saved.owner, saved.title))
        self.assertEqual(
            (request.harness, request.model, request.role, request.sandbox), (saved.harness, saved.model, saved.role, saved.sandbox)
        )
        self.assertEqual(request.resume, "vendor-1")

    def test_list_marks_only_inactive_vendor_sessions_resumable(self):
        for state in ("done", "failed", "stopped", "interrupted", "running", "unknown"):
            for ref in ("vendor-1", None):
                with self.subTest(state=state, ref=ref):
                    scoped, directory = self.create(state=state)
                    scoped.update(directory, **session_record(vendor_ref=ref))
                    expected = state in ("done", "failed", "stopped", "interrupted") and bool(ref)
                    listing = self.server.call("list", {})
                    line = next(line for line in listing["content"][0]["text"].splitlines() if directory.name[:8] in line)
                    self.assertEqual("resumable" in line, expected, line)
                    inspect = self.server.call("list", {"session": directory.name})
                    self.assertFalse(inspect["isError"], inspect)
                    self.assertEqual("resumable" in inspect["content"][0]["text"], expected, inspect)
