"""Retained worker policy invariants, independent of the retired route contract."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

import hermetic  # noqa: F401
from any_agent import CodexAccess

from delegate import harnesses, policy, worker
from delegate.matchers import secret_hit
from delegate.registry import Request
from delegate.shell import git_write


class Policy(unittest.TestCase):
    def test_secrets_exclusions_and_git_ownership(self):
        for text in ("cat ~/.ssh/id_rsa", "cat .env", "cat .env.local", "cat ~/.aws/config"):
            self.assertTrue(secret_hit(text), text)
        for text in ("rg foo --glob '!**/.env*'", "cat .env.example", "grep -r x --exclude=.env ."):
            self.assertIsNone(secret_hit(text), text)
        for text in ("git commit -m x", "git -C . push", "bash -lc 'git checkout -b y'", "git stash", "git branch new"):
            self.assertTrue(git_write(text), text)
        for text in ("git status", "git stash list", "git branch --list", "git worktree list"):
            self.assertIsNone(git_write(text), text)

    def test_hook_rejects_secret_git_and_read_only_writes(self):
        for tool, inputs in [
            ("Bash", {"command": "git push"}),
            ("Read", {"file_path": "/r/.env"}),
            ("Bash", {"command": "touch file"}),
            ("Edit", {"file_path": "file"}),
        ]:
            run = subprocess.run(
                [sys.executable, policy.__file__, "--read-only"],
                input=json.dumps({"tool_name": tool, "tool_input": inputs}),
                check=False,
                text=True,
                capture_output=True,
            )
            self.assertEqual(run.returncode, 2, run.stderr)
        run = subprocess.run(
            [sys.executable, policy.__file__],
            input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "touch file"}}),
            check=False,
            text=True,
            capture_output=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_codex_command_line_skips_the_git_trust_check(self):
        request = Request("codex", "gpt-6-luna", "low", str(Path(__file__).parent), "brief")
        spec = worker.launch_spec(harnesses.make("codex", {}), request, {"attempt_id": "a"}, {}, "codex", "brief")
        self.assertIn("--skip-git-repo-check", spec.argv)

    def test_codex_fixed_access_and_claude_hook(self):
        read = Request("codex", "", "", ".", "")
        access = policy.inputs(read)["access_policy"]
        assert isinstance(access, CodexAccess)
        self.assertEqual(access.sandbox, "read-only")
        self.assertEqual(access.approval, "never")
        self.assertTrue(access.ignore_rules)
        self.assertTrue(access.ignore_user_config)
        self.assertEqual(policy.inputs(read)["access"], ["--skip-git-repo-check"])  # a scout in a non-git cwd must start
        write = Request("codex", "", "", ".", "", write=True)
        write_access = policy.inputs(write)["access_policy"]
        assert isinstance(write_access, CodexAccess)
        self.assertFalse(write_access.network)
        claude = Request("claude", "", "", ".", "")
        self.assertIn("PreToolUse", json.loads(policy.inputs(claude)["settings"])["hooks"])

    def test_worker_cannot_stop_other_workers(self):
        for command in ("kill 123", "pkill server", "killall python", "FOO=1 kill 123"):
            self.assertTrue(policy.problem("Bash", {"command": command}, False))
        self.assertIsNone(policy.problem("Bash", {"command": "kill $!"}, False))

    def test_repository_instructions_are_supplied(self):
        folder = Path.home() / "repo"
        folder.mkdir()
        (folder / ".git").mkdir()
        (folder / "AGENTS.md").write_text("project rule")
        self.assertIn("project rule", policy.instructions(str(folder)))
