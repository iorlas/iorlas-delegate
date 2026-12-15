"""Discovered boundaries preserve native identities, access and hook contracts."""

import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import any_agent as agent
import hermetic  # noqa: F401

from delegate import harness as harness_package
from delegate import harnesses, hosts, policy, quota
from delegate.catalog import CATALOG, MODELS, TIERS
from delegate.discovery import modules
from delegate.registry import Registry, Request


class Roots(unittest.TestCase):
    def test_every_adapter_and_host_is_discovered(self):
        self.assertEqual(set(harnesses.ADAPTERS), {"claude", "codex", "pi", "opencode", "deepseek", "grok", "zai"})
        self.assertEqual({host.kind for host in hosts.HOSTS}, {"claude", "codex"})
        for module in modules("delegate.harness"):
            name = module.__name__.rsplit(".", 1)[-1]
            self.assertIs(harnesses.ADAPTERS[name], module.ADAPTER)
            self.assertIs(module.ADAPTER.models, MODELS[name])
        self.assertTrue(all(alias in CATALOG for aliases in TIERS.values() for alias in aliases))

    def test_discovery_imports_added_modules_without_a_list(self):
        folder = Path.home() / "extensions"
        folder.mkdir()
        (folder / "extra.py").write_text("ADAPTER = object()\n")
        with patch.object(harness_package, "__path__", [*harness_package.__path__, str(folder)]):
            try:
                self.assertIn("delegate.harness.extra", {module.__name__ for module in modules("delegate.harness")})
            finally:
                sys.modules.pop("delegate.harness.extra", None)

    def test_detected_hosts_require_session_identity(self):
        cases = (
            ({"CLAUDECODE": "1"}, "CLAUDE_CODE_SESSION_ID"),
            ({"CLAUDE_CODE_HOST_SESSION_ID": "local"}, "CLAUDE_CODE_SESSION_ID"),
            ({"CLAUDE_CODE_SESSION_ID": ""}, "CLAUDE_CODE_SESSION_ID"),
            ({"CODEX_SANDBOX": "seatbelt"}, "CODEX_THREAD_ID"),
            ({"CODEX_CI": "1"}, "CODEX_THREAD_ID"),
            ({"CODEX_THREAD_ID": ""}, "CODEX_THREAD_ID"),
        )
        for env, variable in cases:
            with self.subTest(env=env), self.assertRaisesRegex(ValueError, variable):
                hosts.detect(env)
        with patch.dict(os.environ, {"CLAUDECODE": "1"}, clear=True), self.assertRaisesRegex(ValueError, "SESSION_ID"):
            Registry()

    def test_host_identity_and_supervisor_transport(self):
        for env, kind, ident, local in (
            ({"CLAUDE_CODE_SESSION_ID": "owner", "CLAUDE_CODE_HOST_SESSION_ID": "local"}, "Claude", "owner", "local"),
            ({"CODEX_THREAD_ID": "thread"}, "Codex", "thread", None),
            (
                {"DELEGATE_PARENT_ID": "owner", "DELEGATE_HOST_KIND": "Claude", "DELEGATE_HOST_SESSION_ID": "local"},
                "Claude",
                "owner",
                "local",
            ),
        ):
            self.assertEqual(hosts.detect(env), hosts.HostInfo(kind, ident, ident, local))
        self.assertIsNone(hosts.detect({}))
        with patch.dict(os.environ, {}, clear=True):
            registry = Registry()
            self.assertEqual((registry.host, registry.parent), ("Unknown", "unscoped"))

    def test_access_options_and_hook_behavior_for_every_adapter(self):
        raw = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "touch file"}})
        for name, adapter in harnesses.ADAPTERS.items():
            for write in (False, True):
                request = Request(name, "", "", str(Path.home()), "brief", write=write)
                extras = policy.inputs(request)
                if name == "pi":
                    self.assertEqual(extras, {"access_policy": agent.PiAccess(trust_project=False)})
                elif name in ("claude", "codex"):
                    access = extras["access_policy"]
                    self.assertIsInstance(access, agent.ClaudeAccess if name == "claude" else agent.CodexAccess)
                    output = io.StringIO()
                    with (
                        patch.object(sys, "argv", ["hook", adapter.hook_flag, *([] if write else ["--read-only"])]),
                        patch.object(sys, "stdin", io.StringIO(raw)),
                        patch.object(sys, "stdout", output),
                    ):
                        self.assertIsNotNone(adapter.hook)
                        if adapter.hook is not None:
                            self.assertEqual(adapter.hook(policy.FILTERS), 0)
                    self.assertEqual(bool(output.getvalue()), not write)
                else:
                    self.assertEqual(extras, {})
                    self.assertIsNone(adapter.hook)

    def test_quota_uses_each_adapter_factory_including_profiles(self):
        with patch.object(harnesses.Adapter, "make", autospec=True, return_value=Mock(quota=Mock(return_value=()))) as make:
            self.assertEqual(quota.snapshot(), {})
        self.assertEqual([call.args[0] for call in make.call_args_list], list(harnesses.ADAPTERS.values()))
