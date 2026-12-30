"""Exercise the launcher without installing dependencies or invoking uv."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import override

import hermetic  # noqa: F401
from hermetic import HANG_CAP

from delegate.process import invoke

ROOT = Path(__file__).resolve().parents[1]


class Launcher(unittest.TestCase):
    @override
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="launch fixture ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.install = self.base / "plugin with spaces"
        self.install.mkdir()
        shutil.copyfile(ROOT / "launch.sh", self.install / "launch.sh")
        (self.install / "uv.lock").write_text("first lock\n")
        self.bin = self.base / "bin"
        self.bin.mkdir()
        for name in ("dirname", "cksum"):
            (self.bin / name).symlink_to(shutil.which(name) or "/usr/bin/" + name)
        self.record = self.base / "record.json"
        self.env = dict(os.environ, PATH=str(self.bin), XDG_CACHE_HOME=str(self.base / "cache"), RECORD=str(self.record))

    def run_launcher(self) -> subprocess.CompletedProcess[str]:
        return invoke(
            subprocess.run,
            ["/bin/sh", str(self.install / "launch.sh")],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=HANG_CAP,
        )

    def fake_uv(self):
        path = self.bin / "uv"
        path.write_text(
            f"#!{os.sys.executable}\n"
            + """import json, os, sys
from pathlib import Path
record = {"args": sys.argv[1:], "env": os.environ["UV_PROJECT_ENVIRONMENT"], "pythonpath": os.environ["PYTHONPATH"]}
Path(os.environ["RECORD"]).write_text(json.dumps(record))
sys.exit(23)
"""
        )
        path.chmod(0o755)

    def test_plugin_command_is_constant_and_reaches_launcher(self):
        manifest_text = (ROOT / ".claude-plugin/plugin.json").read_text()
        manifest = json.loads(manifest_text)
        server = manifest["mcpServers"]["delegate"]
        self.assertNotIn("${", manifest_text)
        self.assertEqual(
            server,
            {"command": "/bin/sh", "args": ["-c", 'exec /bin/sh "$CLAUDE_PLUGIN_ROOT/launch.sh"']},
        )
        self.assertNotIn(manifest["version"], json.dumps(server))
        self.fake_uv()
        command = [server["command"], *server["args"]]
        for root in (ROOT, self.install):
            with self.subTest(root=root):
                result = invoke(
                    subprocess.run,
                    command,
                    env=dict(self.env, CLAUDE_PLUGIN_ROOT=str(root)),
                    capture_output=True,
                    text=True,
                    timeout=HANG_CAP,
                )
                self.assertEqual(result.returncode, 23, result.stderr)
                args = json.loads(self.record.read_text())["args"]
                self.assertEqual(args[:3], ["run", "--project", str(root)])
                self.assertEqual(args[-1], str(root / "src/delegate/server.py"))
        self.record.unlink()
        self.env.pop("CLAUDE_PLUGIN_ROOT", None)
        result = invoke(subprocess.run, command, env=self.env, capture_output=True, text=True, timeout=HANG_CAP)
        self.assertNotEqual(result.returncode, 0, "unset CLAUDE_PLUGIN_ROOT must fail")
        self.assertIn("/launch.sh", result.stderr, "unset CLAUDE_PLUGIN_ROOT must report the missing launcher")
        self.assertFalse(self.record.exists(), "uv must not run without CLAUDE_PLUGIN_ROOT")

    def test_missing_uv(self):
        result = self.run_launcher()
        self.assertEqual(result.returncode, 127)
        self.assertIn("uv is required", result.stderr)

    def test_owner_pythonpath_survives_launcher(self):
        self.fake_uv()
        self.env["PYTHONPATH"] = "/owner/lib::relative"
        self.assertEqual(self.run_launcher().returncode, 23)
        self.assertEqual(json.loads(self.record.read_text())["pythonpath"], str(self.install / "src") + ":/owner/lib::relative")

    def test_spaces_lock_and_status(self):
        self.fake_uv()
        result = self.run_launcher()
        self.assertEqual(result.returncode, 23, result.stderr)
        first = json.loads(self.record.read_text())
        self.assertEqual(
            first["args"],
            [
                "run",
                "--project",
                str(self.install),
                "--locked",
                "--no-dev",
                "--python",
                "3.12",
                "python",
                "-B",
                str(self.install / "src/delegate/server.py"),
            ],
        )
        (self.install / "uv.lock").write_text("second lock\n")
        self.assertEqual(self.run_launcher().returncode, 23)
        self.assertNotEqual(json.loads(self.record.read_text())["env"], first["env"])


class CommandHelp(unittest.TestCase):
    def test_module_help_and_invalid_flag_have_no_side_effects(self):
        # src/delegate/__main__.py is the user CLI; MCP's server.py is a protocol process.
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            env = dict(
                os.environ,
                HOME=directory,
                XDG_DATA_HOME=directory,
                XDG_CONFIG_HOME=directory,
                DELEGATE_CONFIG_DIR=directory,
                PYTHONPATH=str(ROOT / "src"),
                PYTHONDONTWRITEBYTECODE="1",
            )
            for argument, status, output in (("--help", 0, "usage:"), ("--unknown-option", 2, "usage:")):
                with self.subTest(argument=argument):
                    result = invoke(
                        subprocess.run,
                        [sys.executable, "-B", "-m", "delegate", argument],
                        cwd=base,
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=HANG_CAP,
                    )
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertIn(output, result.stdout + result.stderr)
                    self.assertEqual(list(base.iterdir()), [])
