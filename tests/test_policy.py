"""Retained worker policy invariants, independent of the retired route contract."""

import json
import os
import subprocess
import sys
import unittest
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import any_agent as agent
import hermetic  # noqa: F401
from any_agent import CodexAccess
from any_agent.events import Cmd, HarnessEvent, Msg, Tool
from any_agent.policy_hook import hook_input
from any_agent.readiness import Readiness
from any_agent.supervisor import LiveSink
from any_shell_policy import git_write
from hermetic import HANG_CAP
from sessions import session_record

from delegate import harnesses, policy, routing, worker
from delegate.policy import secret_hit
from delegate.process import invoke
from delegate.records import Session
from delegate.registry import Request


def call(tool: str, inputs: dict[str, object]):
    return hook_input(json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": inputs}))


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
            ("Bash", {"command": "python3 -c 'print(42)'"}),
            ("Edit", {"file_path": "file"}),
        ]:
            run = invoke(
                subprocess.run,
                [sys.executable, policy.__file__, "--read-only"],
                input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": inputs}),
                text=True,
                capture_output=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        run = invoke(
            subprocess.run,
            [sys.executable, policy.__file__],
            input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "touch file"}}),
            text=True,
            capture_output=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_codex_command_line_skips_the_git_trust_check(self):
        request = Request("codex", "gpt-6-luna", "low", str(Path(__file__).parent), "brief")
        harness = harnesses.ADAPTERS["codex"].make({})
        self.addCleanup(harness.cleanup)
        spec = worker.launch_spec(harness, request, session_record(attempt_id="a"), {}, "codex", "brief")
        self.assertIn("--skip-git-repo-check", spec.argv)

    def test_codex_fixed_access_and_claude_hook(self):
        read = Request("codex", "", "", ".", "", sandbox="read-only")
        access = policy.inputs(read)["access_policy"]
        if not (isinstance(access, CodexAccess)):
            raise AssertionError
        self.assertEqual(access.sandbox, "read-only")
        self.assertEqual(access.approval, "never")
        self.assertTrue(access.ignore_rules)
        self.assertTrue(access.ignore_user_config)
        self.assertTrue(access.skip_git_repo_check)  # a scout in a non-git cwd must start
        write = Request("codex", "", "", ".", "", write=True)
        write_access = policy.inputs(write)["access_policy"]
        if not (isinstance(write_access, CodexAccess)):
            raise AssertionError
        self.assertEqual(write_access.sandbox, "danger-full-access")
        self.assertIsNone(write_access.network)
        sandboxed = policy.inputs(replace(write, sandbox="workspace-write"))["access_policy"]
        self.assertIsInstance(sandboxed, CodexAccess)
        if not isinstance(sandboxed, CodexAccess):
            raise AssertionError
        self.assertIs(sandboxed.network, False)
        claude = Request("claude", "", "", ".", "/sessions/s1/brief.txt")
        extras = policy.inputs(claude)
        self.assertEqual(extras["read_roots"], ("/sessions/s1",))
        access = extras["access_policy"]
        self.assertIsInstance(access, agent.ClaudeAccess)
        if not isinstance(access, agent.ClaudeAccess) or access.policy_hook is None:
            raise AssertionError
        self.assertEqual(access.policy_hook.command, (sys.executable, policy.__file__, "--read-only"))

    def test_claude_hook_and_brief_directory_reach_launch_settings(self):
        for write in (False, True):
            for resume in (None, "saved-ref"):
                request = Request("claude", "", "", ".", "/sessions/s1/brief.txt", write=write, resume=resume)
                harness = harnesses.ADAPTERS["claude"].make({})
                self.addCleanup(harness.cleanup)
                spec = worker.launch_spec(
                    harness,
                    request,
                    session_record(attempt_id="12345678123456781234567812345678"),
                    {},
                    "claude",
                    "brief",
                )
                settings = json.loads(spec.argv[spec.argv.index("--settings") + 1])
                hook = settings["hooks"]["PreToolUse"][0]["hooks"][0]
                self.assertIn(policy.__file__, hook["command"])
                self.assertEqual("--read-only" in hook["command"], not write)
                self.assertEqual(settings["permissions"]["additionalDirectories"], ["/sessions/s1"])

    def test_codex_role_access_reaches_new_and_resumed_launches(self):
        for mode, build_sandbox in (("open", "danger-full-access"), ("sandboxed", "workspace-write")):
            with patch("delegate.routing.sandbox", return_value={"codex": mode}):
                for role in routing.ROLES:
                    request = routing.apply(Request("", "", "", str(Path.home()), "", role=role), routing.CATALOG["sol"])
                    for resume in (None, "saved-ref"):
                        harness = harnesses.ADAPTERS["codex"].make({})
                        self.addCleanup(harness.cleanup)
                        spec = worker.launch_spec(
                            harness,
                            replace(request, resume=resume),
                            session_record(attempt_id="a"),
                            {},
                            "codex",
                            "brief",
                        )
                        self.assertEqual(request.write, role == "build")
                        sandbox = build_sandbox if request.write else "read-only"
                        if resume:
                            self.assertIn(f'sandbox_mode="{sandbox}"', spec.argv)
                        else:
                            self.assertEqual(spec.argv[spec.argv.index("-s") + 1], sandbox)
                        self.assertIn('approval_policy="never"', spec.argv)
                        self.assertEqual(
                            any("sandbox_workspace_write.network_access" in arg for arg in spec.argv), sandbox == "workspace-write"
                        )

    def test_stream_policy_retains_secret_text_checks_and_filters_tools(self):
        secret_command = "cat ~/" + ".s" + "sh/private-key"
        event = Cmd(id="a", text=secret_command)
        for read_only in (True, False):
            violation = policy.stream_policy(event, read_only=read_only)
            if violation is None:
                raise AssertionError
            self.assertEqual(violation.reason, "read_only" if read_only else "secrets")
        self.assertIsNone(policy.stream_policy(Msg(text=secret_command)))
        findings: list[str] = []
        self.assertIsNone(policy.stream_policy(Tool(id="a", name="edit", arg="file"), read_only=True, findings=findings))
        self.assertEqual(findings, ["reported file edit in read-only role"])
        self.assertIsNone(policy.stream_policy(Tool(id="a", name="edit", arg="file")))

    def test_secret_mentions_are_data_but_path_arguments_are_blocked(self):
        for path in ("~/.ssh", "$HOME/.aws", "${HOME}/.ssh", "/Users/someone/.ssh", "/home/someone/.aws", ".env"):
            for command in (
                f'echo "{path}"',
                f"rg '{path}' src",
                f"rg -e '{path}' src",
                f"rg --glob '*.py' '{path}' src",
                f"rg -g'*.py' '{path}' src",
                f"python -c \"print('{path}')\"",
                f"python - <<'PY'\npath = '{path}'\nPY",
            ):
                with self.subTest(command=command):
                    self.assertIsNone(secret_hit(command))
                    self.assertIsNone(
                        policy.problem(
                            call("Bash", {"command": command}),
                            False,
                        )
                    )
            for command in (
                f"cat {path}",
                f"cp x {path}/y",
                f"ls {path}",
                f"cd {path} && cat config",
                f"rg needle {path}",
                f"rg -f {path} needle.txt",
            ):
                with self.subTest(command=command):
                    self.assertTrue(secret_hit(command))
        self.assertIsNone(
            policy.problem(
                call("Grep", {"pattern": ".ssh", "path": "src"}),
                False,
            )
        )
        self.assertTrue(
            policy.problem(
                call("Read", {"file_path": "/r/.env"}),
                False,
            )
        )
        self.assertTrue(
            policy.problem(
                call("Read", {"file_path": "/r/with spaces/.env"}),
                False,
            )
        )
        for command in ('cat "/r/with spaces/.env"', "echo x <~/.ssh/config", "echo x >~/.ssh/config"):
            self.assertTrue(secret_hit(command), command)

    def test_worker_preserves_policy_stop_reason_and_detail(self):
        brief = Path.home() / "brief"
        brief.write_text("inspect")
        request = Request("codex", "", "", str(Path.home()), str(brief), exe="/fake")
        registry = worker.Registry()
        with patch("delegate.registry.identity", return_value={}):
            directory = registry.create(request)
        request = replace(request, harness_root=str(directory / "harness"))
        sink = worker.ActivitySink(registry, directory, "a", 10000)
        for command, reason, detail in (("cat ~/.ssh/config", "read_only", ".ssh"),):

            def run(
                harness: agent.Harness,
                spec: agent.LaunchSpec,
                timeout: float,
                hooks: agent.RunHooks,
                *,
                live: LiveSink,
                policy: Callable[[HarnessEvent], str | None],
                command: str = command,
            ):
                supervisor = agent.Supervisor(harness, policy=policy)
                self.assertTrue(supervisor.feed([Cmd(id="cmd", text=command)]))
                return supervisor.out

            with patch("delegate.worker.agent.run", side_effect=run):
                result = worker.run_attempt(registry, directory, request, session_record(attempt_id="a"), sink, "brief")
            self.assertEqual(result["liveness"]["state"], "failed")
            self.assertEqual(result["result"]["outcome"], {"reason": reason, "detail": detail, "source": "ours"})

    def test_open_codex_stream_only_stops_for_hard_evidence(self):
        brief = Path.home() / "brief"
        brief.write_text("inspect")
        for role in routing.ROLES:
            request = routing.apply(Request("", "", "", str(Path.home()), str(brief), role=role), routing.CATALOG["sol"])
            registry = worker.Registry()
            with patch("delegate.registry.identity", return_value={}):
                directory = registry.create(request)
            request = replace(request, harness_root=str(directory / "harness"))
            sink = worker.ActivitySink(registry, directory, "a", 10000)
            checked: list[bool] = []

            def run(
                harness: agent.Harness,
                spec: agent.LaunchSpec,
                timeout: float,
                hooks: agent.RunHooks,
                *,
                live: LiveSink,
                policy: Callable[[HarnessEvent], str | None],
                checked: list[bool] = checked,
            ):
                self.assertIsInstance(harness.secret_event, tuple)
                if not isinstance(harness.secret_event, tuple):
                    raise AssertionError("expected command and file observations")
                self.assertIn(Cmd, harness.secret_event)
                commands = ("cat README.md", "touch project-file", "git push", "cat ~/" + ".s" + "sh/private-key")
                for command in commands:
                    supervisor = agent.Supervisor(harness, policy=policy)
                    checked.append(supervisor.feed([Cmd(id="cmd", text=command)]))
                return agent.RunOutcome(rc=0, summary=agent.Summary(rc=0))

            with (
                patch("delegate.worker.agent.run", side_effect=run),
                patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake"))),
            ):
                worker.run_attempt(registry, directory, request, session_record(attempt_id="a"), sink, "brief")
            self.assertEqual(checked, [False, False, False, True])

    def test_non_write_git_violation_becomes_a_problem(self):
        brief = Path.home() / "brief"
        brief.write_text("inspect")
        for write, changed, available in ((False, True, True), (True, True, True), (False, False, True), (False, True, False)):
            request = Request("codex", "", "", str(Path.home()), str(brief), write=write)
            registry = worker.Registry()
            with patch("delegate.registry.identity", return_value={}):
                directory = registry.create(request)
            result = session_record(state="done", stops=[], persistence_errors=[])
            before = {"head": "a", "branch": "main", "unavailable": None if available else "OSError"}
            after = dict(before, head="b" if changed else "a")
            with (
                patch("delegate.worker.run_attempt", return_value=result),
                patch("delegate.worker.git.snapshot", side_effect=[before, after]),
                patch("delegate.worker.identity", return_value={}),
                patch("delegate.worker.notify"),
            ):
                worker.execute(directory)
            saved = registry.read(directory, "result.json")
            observed = "files changed in the working tree during a read-only run; may not come from this worker"
            expected = [observed] if not write and changed and available else []
            self.assertEqual(saved["result"]["problems"], expected)
            self.assertEqual(saved["result"]["git_violation"], changed and available)

    def test_worker_cannot_stop_other_workers(self):
        for command in ("kill 123", "pkill server", "killall python", "FOO=1 kill 123"):
            self.assertTrue(
                policy.problem(
                    call("Bash", {"command": command}),
                    False,
                    hook=True,
                )
            )
        self.assertIsNone(
            policy.problem(
                call("Bash", {"command": "kill $!"}),
                False,
                hook=True,
            )
        )

    def test_worker_stops_its_own_daemon_but_not_a_foreign_process(self):
        env = {**os.environ, "DELEGATE_POLICY_ATTEMPT": "attempt1"}
        mine = invoke(subprocess.Popen, [sys.executable, "-c", "import signal; signal.pause()"], env=env, start_new_session=True)
        theirs = invoke(
            subprocess.Popen, [sys.executable, "-c", "import signal; signal.pause()"], env={**env, "DELEGATE_POLICY_ATTEMPT": "attempt2"}
        )
        self.addCleanup(mine.wait)
        self.addCleanup(theirs.wait)
        self.addCleanup(theirs.terminate)
        self.addCleanup(mine.terminate)
        with patch.dict(os.environ, {"DELEGATE_POLICY_ATTEMPT": "attempt1"}):
            self.assertIsNone(
                policy.problem(
                    call("Bash", {"command": f"kill -9 {mine.pid}"}),
                    False,
                    hook=True,
                )
            )
            hit = policy.problem(
                call("Bash", {"command": f"kill {theirs.pid}"}),
                False,
                hook=True,
            )
            self.assertEqual(hit and hit.detail, "cannot stop processes this worker did not start")
            self.assertIsNotNone(
                policy.problem(
                    call("Bash", {"command": f"kill {mine.pid} {theirs.pid}"}),
                    False,
                    hook=True,
                )
            )
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DELEGATE_POLICY_ATTEMPT", None)
            self.assertIsNotNone(
                policy.problem(
                    call("Bash", {"command": f"kill {mine.pid}"}),
                    False,
                    hook=True,
                )
            )

    def test_run_end_sweeps_only_processes_carrying_the_attempt_token(self):
        sleeper = [sys.executable, "-c", "import signal; signal.pause()"]
        base = {k: v for k, v in os.environ.items() if k != "DELEGATE_POLICY_ATTEMPT"}
        server = {**base, "DELEGATE_POLICY_ATTEMPT": "sweep1"}
        daemon = invoke(subprocess.Popen, sleeper, env=server, start_new_session=True)
        other = invoke(subprocess.Popen, sleeper, env={**base, "DELEGATE_POLICY_ATTEMPT": "sweep2"})
        console = invoke(subprocess.Popen, sleeper, env={**base, "DELEGATE_DATA_DIR": "/nonexistent"}, start_new_session=True)
        plain = invoke(subprocess.Popen, sleeper, env=base)
        for proc in (daemon, other, console, plain):
            self.addCleanup(proc.wait)
            self.addCleanup(proc.kill)
        policy.sweep("sweep1")
        self.assertIsNotNone(daemon.wait(timeout=HANG_CAP))
        for proc in (other, console, plain):
            self.assertIsNone(proc.poll())

    def test_foreign_stop_is_a_denial_not_the_end_of_the_run(self):
        guard = policy.Filter(read_only=False)
        self.assertIsNone(guard(Cmd(id="a", text="kill 123")))
        self.assertIsNone(guard.hit)
        for read_only in (True, False):
            guard = policy.Filter(read_only=read_only, after_fact=True)
            self.assertIsNone(guard(Cmd(id="a", text="pkill server")))
            self.assertIsNone(guard.hit)

    def test_wrapped_foreign_kills_precede_read_only_classification(self):
        for command in ("sudo kill 123", 'echo "$(kill 123)"', "sh -c 'kill 123'"):
            for read_only in (True, False):
                with patch("delegate.policy.read_only_check", side_effect=AssertionError("ownership must run first")):
                    hit = policy.problem(
                        call("Bash", {"command": command}),
                        read_only,
                        hook=True,
                    )
                if hit is None:
                    raise AssertionError
                self.assertEqual(hit.detail, "cannot stop processes this worker did not start")
        self.assertIsNone(
            policy.problem(
                call("Bash", {"command": "env FOO=1 kill $!"}),
                False,
                hook=True,
            )
        )

    def test_unparsable_shell_is_denied_before_execution_for_every_role(self):
        for read_only in (True, False):
            hit = policy.problem(
                call("Bash", {"command": "echo 'unterminated"}),
                read_only,
            )
            if hit is None:
                raise AssertionError
            self.assertEqual(hit.detail, "unparsable command")
            findings: list[str] = []
            self.assertIsNone(policy.stream_policy(Cmd(id="a", text="echo 'unterminated"), read_only, findings))

    def test_verified_file_changes_record_paths_without_changing_outcome(self):
        brief = Path.home() / "brief"
        brief.write_text("inspect")
        for write in (False, True):
            cwd = Path.home() / str(write)
            cwd.mkdir()
            path = cwd / "file"
            path.write_text("before")
            request = Request("codex", "", "", str(cwd), str(brief), write=write)
            registry = worker.Registry()
            with patch("delegate.registry.identity", return_value={}):
                directory = registry.create(request)

            def run(*args: object, path: Path = path) -> Session:
                path.write_text("changed during run")
                return session_record(state="done", outcome=None, stops=[], persistence_errors=[])

            with (
                patch("delegate.worker.run_attempt", side_effect=run),
                patch("delegate.worker.identity", return_value={}),
                patch("delegate.worker.notify"),
            ):
                worker.execute(directory)
            saved = registry.read(directory, "result.json")
            self.assertEqual(saved["liveness"]["state"], "done")
            self.assertIsNone(saved["result"]["outcome"])
            self.assertEqual(
                saved["result"]["problems"],
                []
                if write
                else [
                    "files changed in the working tree during a read-only run: file; may not come from this worker",
                ],
            )

    def test_repository_instructions_are_supplied(self):
        folder = Path.home() / "repo"
        folder.mkdir()
        (folder / ".git").mkdir()
        (folder / "AGENTS.md").write_text("project rule")
        (folder / "CLAUDE.md").write_text("@AGENTS.md\n")
        instructions = policy.instructions(str(folder), write=True)
        self.assertEqual(instructions.count("project rule"), 1)
        self.assertNotIn("@AGENTS.md", instructions)

    def test_worker_output_contract_per_role_and_on_resume(self):
        contract = (
            "Return your whole result as the final message text. Do not create or edit any file and do not run repository "
            "bookkeeping or task-tracker commands, even if project instructions say to; if file output was requested, "
            "give the full contents in your answer and say you could not save it."
        )
        for role in routing.ROLES:
            request = routing.apply(Request("", "", "", str(Path.home()), "", role=role), routing.CATALOG["sol"])
            for resumed in (False, True):
                current = replace(request, role="", resume="saved") if resumed else request
                harness = harnesses.ADAPTERS["codex"].make({})
                self.addCleanup(harness.cleanup)
                spec = worker.launch_spec(harness, current, session_record(attempt_id="a"), {}, "codex", "write a report")
                if not (isinstance(spec.stdin, str)):
                    raise AssertionError
                self.assertEqual(spec.stdin.count(contract), 0 if role == "build" else 1)

    def test_codex_findings_continue_and_persist_one_summary(self):
        brief = Path.home() / "brief"
        brief.write_text("count characters")
        request = Request("codex", "", "", str(Path.home()), str(brief), exe="/fake")
        registry = worker.Registry()
        with patch("delegate.registry.identity", return_value={}):
            directory = registry.create(request)

        def run(
            harness: agent.Harness,
            spec: agent.LaunchSpec,
            timeout: float,
            hooks: agent.RunHooks,
            *,
            live: LiveSink,
            policy: Callable[[HarnessEvent], str | None],
        ):
            for command in (
                "python3 -c 'print(42)'",
                "python3 -c 'print(43)'",
                "node -e 'console.log(42)'",
                "echo x > out",
                "echo y >> out",
                "tee out",
                "git push",
            ):
                supervisor = agent.Supervisor(harness, policy=policy)
                self.assertFalse(supervisor.feed([Cmd(id="cmd", text=command)]))
            return agent.RunOutcome(rc=0, summary=agent.Summary(rc=0, text="42"))

        with (
            patch("delegate.worker.agent.run", side_effect=run),
            patch("delegate.worker.git.snapshot", return_value={"unavailable": "fixture"}),
            patch("delegate.worker.identity", return_value={}),
            patch("delegate.worker.notify"),
        ):
            worker.execute(directory)
        result = registry.read(directory, "result.json")
        self.assertEqual(result["liveness"]["state"], "done")
        findings = [
            "`python3` is not a reading command",
            "`node` is not a reading command",
            "output redirection or command substitution",
            "`tee` is not a reading command",
            "git push",
        ]
        self.assertEqual(result["result"]["problems"], ["command policy findings: " + ", ".join(findings)])
        self.assertEqual(result["result"]["attempts"][0]["result"]["policy_findings"], findings)
        self.assertEqual(result["result"]["attempts"][0]["result"]["problems"], result["result"]["problems"])

    def test_stream_findings_never_stop_and_prechecks_stay_strict(self):
        for command in ("python3 -c 'print(42)'", "node -e 'console.log(42)'"):
            self.assertIsNotNone(policy.problem(call("Bash", {"command": command}), True))
            for after_fact in (False, True):
                guard = policy.Filter(read_only=True, after_fact=after_fact)
                self.assertEqual(guard(Cmd(id="a", text=command)) is None, after_fact)
        for command in (
            "python3 -V; rm file",
            "node -v; git push",
            "python3 -V > report",
            "cp a b",
            "mv a b",
            "tee report",
            "sed -i s/a/b/ file",
            "echo 'unterminated",
        ):
            guard = policy.Filter(read_only=True, after_fact=True)
            self.assertIsNone(guard(Cmd(id="a", text=command)), command)
            self.assertIsNone(guard.hit)
            self.assertTrue(guard.findings)
            self.assertIsNotNone(policy.problem(call("Bash", {"command": command}), True))
        for command in ("python3 -V; cat ~/.ssh/config", "echo $(cat ~/.ssh/config)"):
            guard = policy.Filter(read_only=True, after_fact=True)
            self.assertIsNotNone(guard(Cmd(id="a", text=command)), command)
            if guard.hit is None:
                raise AssertionError
            self.assertEqual(guard.hit.reason, "read_only")
