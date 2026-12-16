"""Client folder bindings use synthetic logins, processes and transcripts only."""

import copy
import json
import os
import subprocess
from collections.abc import Mapping
from dataclasses import replace
from typing import override
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401
from any_agent.readiness import Readiness
from sessions import login_cli, session_record
from test_lanes import LaneFixtures, LaunchFixtures, object_at

from delegate import lanes, worker
from delegate.console_lanes import section
from delegate.environment import worker_env
from delegate.process import invoke
from delegate.server import Server, run_request


class FolderParsing(LaneFixtures):
    def test_strict_folder_values_do_not_echo_paths(self):
        invalid = (
            None,
            12,
            True,
            list[object](),
            dict[str, object](),
            "",
            "relative",
            "~/private",
            "/private/~client",
            "/private/../client",
            "/private/\x00client",
        )
        for raw in invalid:
            value = copy.deepcopy(self.value)
            object_at(value, "lanes", "personal")["login_dir"] = raw
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "lane personal: invalid login folder"):
                lanes.parse(value)
        object_at(self.value, "lanes", "acme")["login_dir"] = str(self.base / "private")
        with self.assertRaisesRegex(ValueError, "lane acme: invalid login folder"):
            lanes.parse(self.value)

    def test_canonical_folder_uniqueness_and_multiple_default_lanes(self):
        folder = self.base / "client-login"
        folder.mkdir()
        alias = self.base / "alias-login"
        alias.symlink_to(folder, target_is_directory=True)
        object_at(self.value, "lanes", "personal")["login_dir"] = str(alias)
        parsed = lanes.parse(self.value)
        self.assertEqual(parsed.lanes["personal"].login_dir, str(folder))
        self.assertEqual(lanes.launch_env(parsed.lanes["personal"], {})["CLAUDE_CONFIG_DIR"], str(folder))
        object_at(self.value, "lanes")["other"] = {"harness": "claude", "kind": "subscription", "login_dir": str(folder)}
        with self.assertRaisesRegex(ValueError, "lane other: duplicate login folder"):
            lanes.parse(self.value)
        for name in ("other", "personal"):
            del object_at(self.value, "lanes", name)["login_dir"]
        self.assertEqual(lanes.parse(self.value).lanes["other"].login_dir, "")

    def test_missing_folder_is_allowed_at_parse_but_refused_at_admission(self):
        folder = str(self.base / "absent-login")
        object_at(self.value, "lanes", "personal")["login_dir"] = folder
        self.write()
        self.assertEqual(self.binding(self.base / "personal")[1].login_dir, folder)
        for selector in ("", "opus"):
            with patch("delegate.harnesses.Adapter.ready") as ready, self.assertRaises(ValueError) as caught:
                run_request({"role": "scout", "model": selector}, str(self.base / "personal"))
            ready.assert_not_called()
            self.assertIn("lane personal: login folder missing", str(caught.exception))
            self.assertNotIn(folder, str(caught.exception))

    def test_regular_file_is_not_a_login_folder(self):
        folder = self.base / "not-a-folder"
        folder.write_text("synthetic")
        object_at(self.value, "lanes", "personal")["login_dir"] = str(folder)
        self.write()
        with self.assertRaisesRegex(ValueError, "lane personal: login folder missing"):
            run_request({"role": "scout"}, str(self.base / "personal"))


class FolderLaunches(LaunchFixtures):
    @override
    def setUp(self):
        super().setUp()
        self.folder = self.base / "client-login"
        self.folder.mkdir()
        object_at(self.value, "lanes", "personal")["login_dir"] = str(self.folder)
        self.write()

    def test_resume_reinjects_folder_and_vendor_transcript_lookup_uses_it(self):
        request = self.request("personal")
        directory, _, specs = self.execute(request)
        self.assertEqual(specs[0].env["CLAUDE_CONFIG_DIR"], str(self.folder))
        row = self.registry.status(directory.name)
        server = Server()
        with patch.object(server, "launch", return_value="resumed") as launch, patch("delegate.server.observation", return_value="gone"):
            server.resume({"session": directory.name}, [row])
        resumed = launch.call_args.args[0]
        _, result, specs = self.execute(resumed)
        self.assertEqual(specs[0].env["CLAUDE_CONFIG_DIR"], str(self.folder))
        self.assertIn("--resume", specs[0].argv)
        transcript = self.folder / "projects" / "synthetic" / "saved.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("synthetic transcript\n")
        harness = agent.ClaudeHarness(env=specs[0].env)
        self.assertEqual(harness.transcript("saved"), str(transcript))
        for path in directory.glob("*.json"):
            self.assertNotIn(str(self.folder), path.read_text())
        self.assertNotIn(str(self.folder), json.dumps(result))

    def test_folder_removed_after_selection_fails_without_dispatch(self):
        request = self.request("personal")
        self.folder.rmdir()
        _, result, specs = self.execute(request)
        self.assertEqual(specs, [])
        self.assertIn("lane personal: login folder missing", json.dumps(result))
        self.assertNotIn(str(self.folder), json.dumps(result))

    def test_ambient_token_and_folder_never_enter_records_or_console(self):
        token = self.env["BETA_AUTH"]
        with patch.dict(os.environ, CLAUDE_CONFIG_DIR="/synthetic/ambient", CLAUDE_CODE_OAUTH_TOKEN=token):
            directory, result, specs = self.execute(self.request("personal"))
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", specs[0].env)
        self.assertEqual(specs[0].env["CLAUDE_CONFIG_DIR"], str(self.folder))
        self.assertNotIn(token, json.dumps(result))
        self.assertNotIn(token, json.dumps(section(self.registry, 0, float("inf"))))
        for path in directory.rglob("*"):
            if path.is_file():
                self.assertNotIn(token, path.read_text(errors="replace"))


class FolderProbes(LaunchFixtures):
    @override
    def setUp(self):
        super().setUp()
        self.folder = self.base / "client-login"
        self.folder.mkdir()
        self.cli = login_cli(self.base)
        self.log = self.base / "probe-env.jsonl"
        object_at(self.value, "lanes", "personal")["login_dir"] = str(self.folder)
        self.write()

    def probe(self, harness: agent.Harness, env: Mapping[str, str], **kwargs: object) -> Readiness:
        if not isinstance(harness, agent.ClaudeHarness):
            self.fail("expected the synthetic login harness")
        ok, reason = harness.login_probe(5, env=env)
        return Readiness(state="ready" if ok else "not_ready", stage="login", executable=str(self.cli), reason=reason)

    def test_readiness_and_launch_record_identical_environments(self):
        for custom in (True, False):
            if not custom:
                del object_at(self.value, "lanes", "personal")["login_dir"]
                self.write()
            request = self.request("personal")
            with (
                patch.dict(
                    os.environ,
                    PATH=str(self.cli.parent),
                    FAKE_LOGIN_RECORD=str(self.log),
                    FAKE_LOGGED_IN="yes",
                    CLAUDE_CONFIG_DIR="/ambient/wrong",
                    CLAUDE_CODE_OAUTH_TOKEN=self.env["BETA_AUTH"],
                ),
                patch("delegate.harnesses.readiness", side_effect=self.probe),
            ):
                env = worker_env(request.cwd)
                env.update(CLAUDE_CONFIG_DIR="/ambient/wrong", CLAUDE_CODE_OAUTH_TOKEN=self.env["BETA_AUTH"])
                self.assertEqual(worker.resolve_exe(request, env, session_record()), str(self.cli))
                harness = agent.ClaudeHarness(env=env)
                spec = worker.launch_spec(harness, request, session_record(attempt_id="a" * 32), env, str(self.cli), "task")
                invoke(subprocess.run, [str(self.cli), "record"], env=spec.env, check=True, timeout=5)
            records = [json.loads(line) for line in self.log.read_text().splitlines()]
            self.assertEqual(records[-2], records[-1])
            self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", records[-1])
            self.assertEqual(records[-1].get("CLAUDE_CONFIG_DIR"), str(self.folder) if custom else None)

    def test_logged_out_lane_fails_with_placeholder_signin_and_no_fallback(self):
        request = replace(self.request("personal"), resume="saved")
        directory = self.registry.create(request)
        with (
            patch.dict(os.environ, PATH=str(self.cli.parent), FAKE_LOGIN_RECORD=str(self.log), FAKE_LOGGED_IN="no"),
            patch("delegate.harnesses.readiness", side_effect=self.probe),
            patch("delegate.worker.agent.run") as run,
            patch("delegate.worker.git.snapshot", return_value={"unavailable": "fixture"}),
        ):
            worker.execute(directory)
        run.assert_not_called()
        result = self.registry.read(directory, "result.json")
        self.assertEqual(result["liveness"]["state"], "failed")
        message = "\n".join(result["result"]["problems"])
        self.assertIn("lane personal", message)
        self.assertIn('CLAUDE_CONFIG_DIR="<absolute-login-folder>" env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN', message)
        self.assertIn("-u CLAUDE_CODE_OAUTH_TOKEN claude auth login", message)
        self.assertNotIn(str(self.folder), message)
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
