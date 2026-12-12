"""Working-tree evidence uses status and file metadata, without attributing concurrent edits."""

import os
import subprocess
import unittest
from pathlib import Path
from typing import override
from unittest.mock import patch

import hermetic

from delegate import git


class FileSnapshots(unittest.TestCase):
    @override
    def setUp(self):
        self.cwd = hermetic.home(Path.home()) / "project"
        self.cwd.mkdir()

    def test_nonrepo_changes_include_created_modified_and_deleted_paths(self):
        changed, deleted = self.cwd / "changed", self.cwd / "deleted"
        changed.write_text("old")
        deleted.write_text("old")
        before = git.snapshot(str(self.cwd), files=True)
        changed.write_text("new")
        os.utime(changed, ns=(1, 1))
        deleted.unlink()
        (self.cwd / "added").write_text("new")
        after = git.snapshot(str(self.cwd), files=True)
        self.assertEqual(
            git.change_problems(before, after),
            [
                "files changed in the working tree during a read-only run: added, changed, deleted; may not come from this worker",
            ],
        )
        self.assertFalse(git.refs_changed(before, after))

    def test_ignored_directories_and_scan_cap(self):
        for name in git.IGNORED - {".git"}:
            folder = self.cwd / name
            folder.mkdir()
            (folder / "noise").write_text("ignored")
        for index in range(3):
            (self.cwd / str(index)).write_text("x")
        with patch("delegate.git.FILE_CAP", 2):
            snapshot = git.snapshot(str(self.cwd), files=True)
        self.assertEqual(set(snapshot["files"]), {"0", "1"})
        self.assertTrue(snapshot["files_capped"])

    def test_git_dirty_file_updates_are_visible_even_when_status_is_unchanged(self):
        (self.cwd / ".git").mkdir()
        path = self.cwd / "dirty"
        path.write_text("old")
        status = subprocess.CompletedProcess([], 0, stdout=b" M dirty\0?? added\0")
        with patch("delegate.git.subprocess.run", return_value=status) as run:
            before = git.snapshot(str(self.cwd), files=True)
            path.write_text("new")
            os.utime(path, ns=(1, 1))
            (self.cwd / "added").write_text("new")
            after = git.snapshot(str(self.cwd), files=True)
        self.assertEqual(
            git.change_problems(before, after),
            [
                "files changed in the working tree during a read-only run: added, dirty; may not come from this worker",
            ],
        )
        args, kwargs = run.call_args
        self.assertIn("--porcelain=v1", args[0])
        self.assertIn("--untracked-files=all", args[0])
        self.assertEqual(kwargs["env"]["GIT_OPTIONAL_LOCKS"], "0")

    def test_git_renames_and_missing_paths(self):
        (self.cwd / ".git").mkdir()
        (self.cwd / "new name").write_text("new")
        status = subprocess.CompletedProcess([], 0, stdout=b"R  new name\0old name\0 D deleted\0?? node_modules/noise\0")
        with patch("delegate.git.subprocess.run", return_value=status):
            snapshot = git.snapshot(str(self.cwd), files=True)
        self.assertEqual(set(snapshot["files"]), {"new name", "old name", "deleted"})
        self.assertEqual(snapshot["files"]["deleted"], (" D", None))

    def test_failed_observation_does_not_invent_changes(self):
        (self.cwd / ".git").mkdir()
        with patch("delegate.git.subprocess.run", side_effect=OSError("unavailable")):
            failed = git.snapshot(str(self.cwd), files=True)
        self.assertEqual(failed["files_unavailable"], "OSError")
        self.assertEqual(git.change_problems({"files": {"a": (1, 1)}}, failed), [])

    def test_change_summary_shows_five_paths_and_remaining_count(self):
        before = {"files": dict[str, tuple[int, int]]()}
        after = {"files": {str(index): (1, 1) for index in range(8)}}
        self.assertEqual(
            git.change_problems(before, after),
            [
                "files changed in the working tree during a read-only run: 0, 1, 2, 3, 4 +3 more; may not come from this worker",
            ],
        )


if __name__ == "__main__":
    unittest.main()
