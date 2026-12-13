"""Mise trust stays within the selected cwd and the child environment."""

import os
import tempfile
import unittest
from pathlib import Path
from typing import override

import hermetic  # noqa: F401

from delegate.environment import worktree_env


def linked_fixture(base: Path) -> Path:
    """Model Git metadata without running Git or creating a registered worktree."""
    root = base / "linked"
    dot = base / "main/.git/worktrees/linked"
    root.mkdir(parents=True)
    dot.mkdir(parents=True)
    (root / ".git").write_text(f"gitdir: {dot}\n")
    (dot / "commondir").write_text("../..\n")
    (dot / "gitdir").write_text(str(root / ".git") + "\n")
    return root


class WorktreeEnvironment(unittest.TestCase):
    @override
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = linked_fixture(self.base)
        self.config = self.root / ".config/mise.toml"
        self.config.parent.mkdir()
        self.config.write_text('[tools]\nuv = "0.13.0"\n')

    def test_exact_config_paths_preserve_owner_grants_without_mutating_input(self):
        env = {"MISE_TRUSTED_CONFIG_PATHS": "/owner/config", "PATH": "/bin"}
        result = worktree_env(env, str(self.root))
        self.assertEqual(result["MISE_TRUSTED_CONFIG_PATHS"], os.pathsep.join(("/owner/config", str(self.config))))
        self.assertEqual(env["MISE_TRUSTED_CONFIG_PATHS"], "/owner/config")
        self.assertEqual(result["PATH"], "/bin")

    def test_nested_cwd_never_trusts_worktree_root_or_parents(self):
        nested = self.root / "nested"
        nested.mkdir()
        self.assertEqual(worktree_env({}, str(nested)), {})
        config = nested / "mise.toml"
        config.write_text("[tools]\n")
        self.assertEqual(worktree_env({}, str(nested)), {"MISE_TRUSTED_CONFIG_PATHS": str(config)})

    def test_regular_checkout_and_non_git_directory_receive_no_grant(self):
        for name in ("downloaded", "plain"):
            root = self.base / name
            root.mkdir()
            (root / "mise.toml").write_text("[tools]\n")
            if name == "downloaded":
                (root / ".git").mkdir()
            self.assertEqual(worktree_env({}, str(root)), {})

    def test_missing_or_forged_metadata_receives_no_grant(self):
        dot = self.base / "main/.git/worktrees/linked"
        for name, value in (("gitdir", "/different/.git"), ("commondir", "/missing")):
            path = dot / name
            old = path.read_text()
            path.write_text(value)
            self.assertEqual(worktree_env({}, str(self.root)), {})
            path.write_text(old)
        (dot / "commondir").unlink()
        self.assertEqual(worktree_env({}, str(self.root)), {})

    def test_symlinked_config_and_config_directory_receive_no_grant(self):
        external = self.base / "outside.toml"
        external.write_text("[tools]\n")
        self.config.unlink()
        self.config.symlink_to(external)
        self.assertEqual(worktree_env({}, str(self.root)), {})
        self.config.unlink()
        self.config.parent.rmdir()
        self.config.parent.symlink_to(self.base, target_is_directory=True)
        (self.base / "mise.toml").write_text("[tools]\n")
        self.assertEqual(worktree_env({}, str(self.root)), {})

    def test_path_separator_cannot_expand_trust(self):
        root = self.root.rename(self.base / "linked:other")
        (self.base / "main/.git/worktrees/linked/gitdir").write_text(str(root / ".git"))
        self.assertEqual(worktree_env({}, str(root)), {})
