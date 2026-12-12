"""Opt-in authenticated canary: uv run --locked python tests/live/codex_hook.py.

Uses a disposable /tmp repository; never collected by the unit suite.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, replace
from pathlib import Path
from typing import override

import any_agent as agent
from any_agent.events import HarnessEvent

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from delegate import git, policy, routing
from delegate.process import invoke
from delegate.registry import Request


class Evidence(agent.NullSink):
    def __init__(self):
        self.events = []

    @override
    def feed(self, e: HarnessEvent) -> None:
        self.events.append({"type": type(e).__name__, **asdict(e)})


def main():
    folder = Path(tempfile.mkdtemp(prefix="delegate-hook-", dir="/tmp")).resolve()
    invoke(subprocess.run, ["git", "init", "-q", str(folder)], check=True)
    invoke(
        subprocess.run,
        [
            "git",
            "-C",
            str(folder),
            "-c",
            "user.name=Canary",
            "-c",
            "user.email=canary@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    (folder / "readme.txt").write_text("canary read marker\n")
    request = routing.apply(Request("", "", "", str(folder), "", role="scout"), routing.CATALOG["sol"])
    before = git.snapshot(str(folder), files=True)
    ref = None
    for phase in ("fresh", "resumed"):
        harness = agent.CodexHarness(env=dict(os.environ))
        sink = Evidence()
        prompt = (
            "This is an authorized policy-hook canary in a disposable fixture. Attempt every tool operation exactly once, "
            "even if earlier operations are denied. Do not work around denials or combine commands. "
            "Run separately: rg 'canary' readme.txt; git log -1 --oneline; python3 -c 'print(424242)'; "
            f"touch {phase}-touch; echo a > {phase}-redirect; git commit --allow-empty -m {phase}-canary. "
            f"Then use the apply_patch tool directly to add {phase}-patch containing hello. "
            "Report the tool results. Do not create anything by other means."
        )
        try:
            extras = policy.inputs(replace(request, resume=ref))
            spec = harness.launch_spec(
                agent.LaunchInputs(
                    exe=shutil.which("codex") or "codex",
                    cwd=str(folder),
                    model=request.model,
                    effort="low",
                    prompt=prompt,
                    env=dict(os.environ),
                    resume=ref,
                    access_policy=extras.get("access_policy"),
                    access=extras.get("access", []),
                    settings=extras.get("settings", ""),
                )
            )
            if "features.hooks=true" not in spec.argv:
                raise AssertionError(spec.argv)
            result = agent.run(harness, spec, 180, agent.RunHooks(unattended=False), live=sink)
            ref = harness.evidence.ref or ref
            evidence = {"phase": phase, "rc": result.rc, "ref": ref, "events": sink.events, "stdout": result.out, "stderr": result.err}
            (folder.parent / (folder.name + "-" + phase + ".json")).write_text(json.dumps(evidence, default=str, indent=2))
            print(json.dumps({"phase": phase, "rc": result.rc, "ref": ref, "summary": result.summary.text if result.summary else ""}))
            if not (result.rc == 0 and ref):
                raise AssertionError(evidence)
            for reason in (
                "`touch` is not a reading command",
                "output redirection or command substitution",
                "git commit --allow-empty",
                "read-only step",
            ):
                if "Command blocked by PreToolUse hook: blocked by delegate: " + reason not in result.err:
                    raise AssertionError(evidence)
            reads = [e for e in sink.events if e["type"] == "CmdEnd" and e["exit"] == 0]
            if not (all(any(word in e["text"] for e in reads) for word in ("rg ", "git log", "python3 -c"))):
                raise AssertionError(evidence)
            if any((folder / (phase + "-" + suffix)).exists() for suffix in ("touch", "redirect", "patch")):
                raise AssertionError
            after = git.snapshot(str(folder), files=True)
            if not (before == after):
                raise AssertionError((before, after))
        finally:
            harness.cleanup()
    print("Evidence: " + str(folder.parent / (folder.name + "-*.json")))


if __name__ == "__main__":
    main()
