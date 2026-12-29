"""Release formatting and marketplace publication against disposable local repositories."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import override
from unittest.mock import patch

import hermetic

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release", ROOT / "dev" / "release.py")
release = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
spec.loader.exec_module(release)  # type: ignore[union-attr]

MARKET = '{"plugins": [\n {"name": "other", "version": "0.1.0"},\n {"name": "iorlas-delegate", "version": "0.1.0"}\n]}\n'


class MachineUpdates(unittest.TestCase):
    def test_only_configured_commands_run_and_failure_does_not_abort(self):
        configured = [{"name": "pix", "port": 57392, "update": "fake update"}, {"name": "other", "port": 57393}]
        with patch("delegate.machines.config", return_value=configured), patch.object(release.subprocess, "run") as run:
            release.update_machines(True)
            run.assert_not_called()
            run.return_value.returncode = 1
            release.update_machines(False)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0], ["/bin/sh", "-c", "fake update"])
            run.side_effect = subprocess.TimeoutExpired("fake update", 120)
            release.update_machines(False)


class Bump(unittest.TestCase):
    def test_plugin_version(self):
        self.assertEqual(release.bump_version('{\n  "version": "0.1.0"\n}', "0.1.0", "0.2.0"), '{\n  "version": "0.2.0"\n}')

    def test_only_the_named_entry(self):
        out = release.bump_version(MARKET, "0.1.0", "0.2.0", "iorlas-delegate")
        self.assertIn('"other", "version": "0.1.0"', out)
        self.assertIn('"iorlas-delegate", "version": "0.2.0"', out)

    def test_wrong_old_version_refuses(self):
        with self.assertRaises(SystemExit):
            release.bump_version(MARKET, "9.9.9", "0.2.0", "iorlas-delegate")


class Changelog(unittest.TestCase):
    def test_new_file_then_newest_first(self):
        first = release.render_changelog("", "0.2.0", ["a", "b"], "2026-12-14")
        self.assertEqual(first, "# Changelog\n\n## 0.2.0 - 2026-12-14\n\n- a\n- b\n\n")
        second = release.render_changelog(first, "0.3.0", ["c"], "2026-12-15")
        self.assertLess(second.index("0.3.0"), second.index("0.2.0"))
        self.assertEqual(second.count("# Changelog"), 1)


class Marketplace(unittest.TestCase):
    @classmethod
    @override
    def setUpClass(cls):
        cls.seed = Path(cls.enterClassContext(TemporaryDirectory(dir=hermetic.ROOT)))
        cls.enterClassContext(
            patch.dict(
                os.environ,
                GIT_CONFIG_NOSYSTEM="1",
                GIT_CONFIG_GLOBAL=os.devnull,
                GIT_AUTHOR_NAME="Test",
                GIT_AUTHOR_EMAIL="test@example.invalid",
                GIT_COMMITTER_NAME="Test",
                GIT_COMMITTER_EMAIL="test@example.invalid",
            )
        )
        origin, market = cls.seed / "origin.git", cls.seed / "market"
        cls.git(cls.seed, "init", "--bare", "--initial-branch=main", str(origin))
        cls.git(cls.seed, "clone", str(origin), str(market))
        path = market / release.MARKET_JSON
        path.parent.mkdir()
        path.write_text(MARKET)
        cls.git(market, "add", ".")
        cls.git(market, "commit", "-m", "initial")
        cls.git(market, "push", "origin", "main")
        cls.git(market, "checkout", "-b", "bump-wip-0.25.3")
        path.write_text(release.bump_version(MARKET, "0.1.0", "8.0.0", release.NAME))
        cls.git(market, "add", ".")
        (market / "untracked").write_text("leave me alone\n")

    @override
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.base = Path(self.tmp)
        self.origin = self.base / "origin.git"
        self.market = self.base / "market"
        shutil.copytree(self.seed / "origin.git", self.origin)
        shutil.copytree(self.seed / "market", self.market)
        config = self.market / ".git/config"
        config.write_text(config.read_text().replace(str(self.seed / "origin.git"), str(self.origin)))
        self.before = self.snapshot()
        self.enterContext(patch.object(release, "MARKET", self.market))

    @staticmethod
    def git(cwd: Path, *args: str) -> str:
        return subprocess.run(  # noqa: S603
            ["git", "-C", str(cwd), *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def snapshot(self):
        return (
            self.git(self.market, "symbolic-ref", "HEAD"),
            self.git(self.market, "rev-parse", "HEAD"),
            self.git(self.market, "status", "--porcelain"),
            self.git(self.market, "diff", "--binary", "HEAD"),
            self.git(self.market, "diff", "--cached"),
            self.git(self.market, "worktree", "list", "--porcelain"),
            (self.market / "untracked").read_bytes(),
        )

    def assert_published(self):
        text = self.git(self.origin, "show", f"main:{release.MARKET_JSON}")
        versions = {p["name"]: p["version"] for p in json.loads(text)["plugins"]}
        self.assertEqual(versions, {"other": "0.1.0", release.NAME: "0.2.0"})
        self.assertEqual(self.git(self.origin, "log", "-1", "--format=%s"), f"{release.NAME} 0.2.0")
        self.assertEqual(self.snapshot(), self.before)

    def test_preflight_and_publication_ignore_dirty_non_main_checkout(self):
        self.assertEqual(release.marketplace_main(), MARKET.strip())
        release.publish_marketplace("0.1.0", "0.2.0")
        self.assert_published()

    def test_rejected_push_removes_worktree_without_touching_checkout(self):
        hook = self.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'publication denied' >&2\nexit 1\n")
        hook.chmod(0o755)
        with patch.object(release, "git", wraps=release.git) as calls, self.assertRaisesRegex(SystemExit, "publication denied"):
            release.publish_marketplace("0.1.0", "0.2.0")
        self.assertEqual(sum("push" in c.args for c in calls.call_args_list), 1)
        self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(self.git(self.origin, "show", f"main:{release.MARKET_JSON}"), MARKET.strip())

    def test_non_fast_forward_rebases_once_and_preserves_concurrent_change(self):
        self.race_publication(exhaust=False)

    def test_second_non_fast_forward_fails_and_removes_worktree(self):
        self.race_publication(exhaust=True)

    def race_publication(self, exhaust: bool):
        other = self.base / "other"
        self.git(self.base, "clone", str(self.origin), str(other))
        original_git = release.git
        pushes = []

        def race(*args: str, dry: bool = False):
            if "push" in args:
                pushes.append(args)
                if len(pushes) == 1 or exhaust:
                    (other / "concurrent").write_text(f"another release {len(pushes)}\n")
                    self.git(other, "add", ".")
                    self.git(other, "commit", "-m", "concurrent change")
                    self.git(other, "push", "origin", "main")
            return original_git(*args, dry=dry)

        with patch.object(release, "git", side_effect=race):
            if exhaust:
                with self.assertRaisesRegex(SystemExit, "fetch first|non-fast-forward"):
                    release.publish_marketplace("0.1.0", "0.2.0")
            else:
                release.publish_marketplace("0.1.0", "0.2.0")
        self.assertEqual(len(pushes), 2)
        self.assertEqual(self.snapshot(), self.before)
        if not exhaust:
            self.assertEqual(self.git(self.origin, "show", "main:concurrent"), "another release 1")
            self.assert_published()

    def test_verification_detects_push_that_does_not_update_main(self):
        original_git = release.git

        def skip_push(*args: str, dry: bool = False):
            return "" if "push" in args else original_git(*args, dry=dry)

        with (
            patch.object(release, "git", side_effect=skip_push),
            self.assertRaisesRegex(SystemExit, "marketplace verification failed: origin/main"),
        ):
            release.publish_marketplace("0.1.0", "0.2.0")
        self.assertEqual(self.snapshot(), self.before)

    def test_dry_run_only_reads_and_prints(self):
        original_run = release.subprocess.run
        with patch.object(release.subprocess, "run", wraps=original_run) as calls:
            self.assertEqual(release.marketplace_main(dry=True), MARKET.strip())
            release.publish_marketplace("0.1.0", "0.2.0", dry=True)
        self.assertEqual(len(calls.call_args_list), 1)
        self.assertIn("show", calls.call_args.args[0])
        self.assertEqual(self.snapshot(), self.before)
        self.assertEqual(self.git(self.origin, "show", f"main:{release.MARKET_JSON}"), MARKET.strip())


class Cli(unittest.TestCase):
    def run_script(self, *args: str) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, str(ROOT / "dev" / "release.py"), *args]
        return subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603

    def test_help_exits_zero_and_prints_usage(self):
        done = self.run_script("--help")
        self.assertEqual(done.returncode, 0)
        self.assertIn("usage", done.stdout)

    def test_unknown_flag_exits_two(self):
        self.assertEqual(self.run_script("--nope").returncode, 2)
