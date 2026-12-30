"""Mise trust stays within the selected cwd and the child environment."""

import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from typing import override
from unittest.mock import patch

import hermetic  # noqa: F401
from sessions import session_record

from delegate import harnesses, worker
from delegate.environment import python_env, without_launcher_env, worker_env, worktree_env
from delegate.process import invoke
from delegate.registry import Request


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


class PythonPathEnvironment(unittest.TestCase):
    def test_only_plugin_entry_is_removed(self):
        plugin = str(Path(__file__).resolve().parents[1] / "src")
        for value, expected in (
            (plugin, None),
            (plugin + ":/owner/lib::relative", "/owner/lib::relative"),
            ("/owner/lib:" + plugin + ":/owner/other", "/owner/lib:/owner/other"),
            ("/owner/lib", "/owner/lib"),
            ("", ""),
        ):
            with self.subTest(value=value), patch.dict(os.environ, PYTHONPATH=value):
                original = dict(os.environ)
                self.assertEqual(without_launcher_env(original).get("PYTHONPATH"), expected)
                self.assertEqual(worker_env(os.getcwd()).get("PYTHONPATH"), expected)
                self.assertEqual(os.environ["PYTHONPATH"], value)

    def test_entry_import_cleans_pythonpath_for_descendants(self):
        plugin = str(Path(__file__).resolve().parents[1] / "src")
        for module in ("delegate.server", "delegate.worker", "delegate.web"):
            with self.subTest(module=module):
                result = invoke(
                    subprocess.run,
                    [sys.executable, "-c", f"import {module}; import os; assert os.environ['PYTHONPATH'] == '/owner/lib::relative'"],
                    env=dict(os.environ, PYTHONPATH=plugin + ":/owner/lib::relative"),
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_internal_child_path_is_private_across_fresh_and_resumed_vendors(self):
        owners: tuple[dict[str, str], ...] = ({}, {"PYTHONPATH": ""}, {"PYTHONPATH": "/owner/lib::relative"})
        for owner in owners:
            internal = python_env(owner)
            self.assertEqual(without_launcher_env(internal), owner)
            for name, adapter in harnesses.ADAPTERS.items():
                for resume in (None, "saved-session"):
                    with (
                        self.subTest(owner=owner, harness=name, resume=resume),
                        patch.dict(os.environ, internal),
                        patch("any_agent.harnesses.pi.installed_version", return_value="0.0.0"),
                    ):
                        request = Request(
                            name,
                            next(iter(adapter.models.values()))[0] if adapter.models else "",
                            "",
                            str(Path.home()),
                            str(Path.home() / "brief"),
                        )
                        env = worker_env(request.cwd)
                        harness = adapter.make(env, Path.home() / "harness" / name)
                        self.addCleanup(harness.cleanup)
                        spec = worker.launch_spec(
                            harness, replace(request, resume=resume), session_record(attempt_id="a" * 32), env, "/fake/vendor", "task"
                        )
                        self.assertEqual(spec.env.get("PYTHONPATH"), owner.get("PYTHONPATH"))
