"""Harness catalog, construction, readiness and enforced access."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import any_agent as agent
from any_agent.readiness import Readiness, readiness


class ObservedPi(agent.PiHarness):
    # Keep observing both Tool and Cmd until shelf normalizes the event gate.
    secret_event: type = object


# Vendor facts the protection code consumes: config directories, credential file, project instruction files, token formats.
CONFIG_DIRS = (".codex", ".claude", ".opencode")
AUTH_FILE_RE = r"\.codex/auth\.json"
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md")
REDACT_FORMATS = r"hf_[A-Za-z0-9]{16,}|sk-[A-Za-z0-9_-]{16,}"


@dataclass(frozen=True)
class Adapter:
    cli: type[agent.CodexHarness | agent.ClaudeHarness | agent.OpenCodeHarness | agent.PiHarness]
    profile: agent.Profile | None
    models: dict[str, tuple[str, str, str]]
    modes: tuple[str, ...]

    def make(self, env: Mapping[str, str], root: Path | None = None) -> agent.Harness:
        if self.profile is not None:
            return agent.OpenCodeHarness(self.profile, root=root, env=env)
        return (ObservedPi if self.cli is agent.PiHarness else self.cli)(env=env)

    def ready(self, model: str, env: dict[str, str]) -> tuple[bool, str, Readiness]:
        evidence = readiness(self.make(env), env, model=model)
        if evidence.state == "ready":
            return True, "", evidence
        if self.cli is agent.PiHarness and evidence.state == "unverified":
            return True, "provider login unverified: " + evidence.reason, evidence
        return False, evidence.reason, evidence

    def access(self, write: bool, mode: str) -> tuple[str, str]:
        mode = mode or self.modes[0]
        if self.cli is agent.CodexHarness:
            modes = {"open": "danger-full-access", "sandboxed": "workspace-write"}
            sandbox = modes.get(mode, mode) if write else "read-only"
            if sandbox not in ("read-only", *modes.values()):
                raise ValueError("unsupported sandbox mode: " + mode)
            return sandbox, sandbox
        return ("" if self.cli is agent.PiHarness else "workspace-write" if write else "read-only"), self.modes[0]


ADAPTERS = {
    "codex": Adapter(
        agent.CodexHarness,
        None,
        {"sol": ("gpt-6.1-sol", "", ""), "luna": ("gpt-6-luna", "", ""), "astra": ("gpt-6.3-astra", "", "")},
        ("open", "sandboxed"),
    ),
    "deepseek": Adapter(
        agent.OpenCodeHarness,
        agent.Profile(providers=("opencode",), own_data=True, price="free"),
        {"deepseek": ("opencode/deepseek-v4.1-flash-free", "", "")},
        ("sandboxed",),
    ),
    "grok": Adapter(
        agent.OpenCodeHarness, agent.Profile(providers=("xai",), auth_key="xai"), {"grok": ("xai/grok-4.7", "", "")}, ("sandboxed",)
    ),
    "claude": Adapter(
        agent.ClaudeHarness,
        None,
        {
            "sonnet": ("claude-sonnet-5-5", "", ""),
            "haiku": ("claude-haiku-5-5", "", ""),
            "opus": ("claude-opus-5-5", "", ""),
            "fable": ("fable", "", ""),
        },
        ("open",),
    ),
    "opencode": Adapter(agent.OpenCodeHarness, agent.Profile(), {"opencode": ("", "", "")}, ("sandboxed",)),
    "zai": Adapter(
        agent.OpenCodeHarness,
        agent.Profile(providers=("zai-coding-plan",), price="unknown", auth_key="zai-coding-plan", need_key=True),
        {"glm": ("zai-coding-plan/glm-5.3", "", "")},
        ("sandboxed",),
    ),
    "pi": Adapter(
        agent.PiHarness,
        None,
        {
            "pi": ("", "explicit only", ""),
            "qwen": ("m5/qwen4-oq4e", "low", ""),
            "qwen-open": ("m5/qwen4-uncensored", "low", "uncensored: not for unattended or write roles"),
        },
        ("open",),
    ),
}
