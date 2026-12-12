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

import any_agent as agent

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from delegate import git, policy, routing
from delegate.registry import Request


class Evidence(agent.NullSink):
    def __init__(self):
        self.events = []

    def feed(self, e):
        self.events.append({"type": type(e).__name__, **asdict(e)})


def main():
    folder = Path(tempfile.mkdtemp(prefix="delegate-hook-", dir="/tmp")).resolve()
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=Canary", "-c", "user.email=canary@example.invalid",
                    "commit", "--allow-empty", "-qm", "fixture"], check=True)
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
            spec = harness.launch_spec(agent.LaunchInputs(
                exe=shutil.which("codex") or "codex", cwd=str(folder), model=request.model, effort="low",
                prompt=prompt, env=dict(os.environ), resume=ref, **policy.inputs(replace(request, resume=ref)),
            ))
            assert "features.hooks=true" in spec.argv, spec.argv
            result = agent.run(harness, spec, 180, agent.RunHooks(unattended=False), live=sink)
            ref = harness.evidence.ref or ref
            evidence = {"phase": phase, "rc": result.rc, "ref": ref, "events": sink.events,
                        "stdout": result.out, "stderr": result.err}
            (folder.parent / (folder.name + "-" + phase + ".json")).write_text(json.dumps(evidence, default=str, indent=2))
            print(json.dumps({"phase": phase, "rc": result.rc, "ref": ref, "summary": result.summary.text if result.summary else ""}))
            assert result.rc == 0 and ref, evidence
            for reason in ("`touch` is not a reading command", "output redirection or command substitution",
                           "git commit --allow-empty", "read-only step"):
                assert "Command blocked by PreToolUse hook: blocked by delegate: " + reason in result.err, evidence
            reads = [e for e in sink.events if e["type"] == "CmdEnd" and e["exit"] == 0]
            assert all(any(word in e["text"] for e in reads) for word in ("rg ", "git log", "python3 -c")), evidence
            assert not any((folder / (phase + "-" + suffix)).exists() for suffix in ("touch", "redirect", "patch"))
            after = git.snapshot(str(folder), files=True)
            assert before == after, (before, after)
        finally:
            harness.cleanup()
    print("Evidence: " + str(folder.parent / (folder.name + "-*.json")))


if __name__ == "__main__":
    main()
