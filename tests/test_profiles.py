"""OpenCode provider isolation survives export and resume."""

import os
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import hermetic  # noqa: F401
from any_agent.readiness import Readiness

from delegate import harnesses, policy, worker
from delegate.registry import Registry, Request
from delegate.worker import agent

NATIVE = {"pid": 7654321, "pgid": 7654321, "start": "123", "boot": "fixture"}


class Profiles(unittest.TestCase):
    def test_deepseek_export_and_resume_keep_isolated_data(self):
        env = dict(os.environ, DELEGATE_DATA_DIR=str(Path.home() / "data"), CLAUDE_CODE_SESSION_ID="parent")
        brief = Path.home() / "brief"
        brief.write_text("task")
        with (
            patch.dict(os.environ, env),
            patch("delegate.registry.identity", return_value=NATIVE),
            patch("delegate.worker.identity", return_value=NATIVE),
        ):
            registry = Registry()
            request = Request("deepseek", "opencode/deepseek-v4.1-flash-free", "medium", str(Path.home()), str(brief))
            seen: list[agent.LaunchSpec] = []
            exports: list[dict[str, str]] = []
            roots: list[Path | None] = []
            real_make = harnesses.Adapter.make

            def make(name: harnesses.Adapter, env: dict[str, str], root: Path | None):
                roots.append(root)
                harness = real_make(name, env, root)

                def record(env: dict[str, str]) -> None:
                    exports.append(env)

                export_patch = patch.object(harness, "export", side_effect=record)
                export_patch.start()
                self.addCleanup(export_patch.stop)
                return harness

            def run(harness: agent.Harness, spec: agent.LaunchSpec, timeout: float, hooks: agent.RunHooks, **kwargs: object):
                seen.append(spec)
                if hooks.started is None:
                    raise AssertionError
                hooks.started(agent.procs.Worker(pid=NATIVE["pid"], pgid=NATIVE["pgid"], start=NATIVE["start"], boot=NATIVE["boot"]))
                harness.evidence.ref = "saved"
                return agent.RunOutcome(rc=0, summary=agent.Summary(rc=0, res={"ref": "saved"}))

            with (
                patch("delegate.harnesses.Adapter.ready", return_value=(True, "", Readiness(state="ready", executable="/fake/opencode"))),
                patch("delegate.harnesses.Adapter.make", autospec=True, side_effect=make),
                patch("delegate.worker.agent.run", side_effect=run),
            ):
                first = registry.create(request)
                worker.execute(first)
                saved = registry.request(first)
                second = registry.create(replace(saved, resume="saved"))
                worker.execute(second)
            self.assertEqual(registry.read(second, "result.json")["liveness"]["state"], "done")
            self.assertEqual(roots[0], roots[1])
            self.assertEqual(seen[0].env["XDG_DATA_HOME"], seen[1].env["XDG_DATA_HOME"])
            self.assertEqual(exports[0]["XDG_DATA_HOME"], seen[0].env["XDG_DATA_HOME"])
            self.assertTrue(Path(seen[0].env["XDG_DATA_HOME"]).is_relative_to(registry.root))
            for spec, directory in zip(seen, (first, second), strict=True):
                self.assertEqual(spec.stdin.count(policy.brief_instruction(registry.request(directory).brief)), 1)
            self.assertIn("saved", seen[1].argv)
            self.assertEqual(harnesses.ADAPTERS["grok"].profile, agent.Profile(providers=("xai",), auth_key="xai"))
