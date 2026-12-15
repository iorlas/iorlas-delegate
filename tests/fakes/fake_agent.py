"""A fake agent CLI: prints a scripted Claude stream-json and does what the scenario says. No model, no network.

usage: fake_agent.py SCENARIO   (stdin is read and dropped, like a CLI that takes its brief there)
  normal    two events, a result, exit 0
  stall     one tool_use event, then silence until stopped (SIGTERM ends it)
  held/gap  one event, then waits for the test to create cwd/go before the result
"""

import json
import os
import signal
import sys
from pathlib import Path

from hermetic import wait_for


def say(**kw: object) -> None:
    print(json.dumps(kw), flush=True)


TOOL = dict(
    type="assistant",
    message={
        "id": "m1",
        "stop_reason": "tool_use",
        "usage": {"input_tokens": 3, "output_tokens": 1},
        "content": [{"type": "tool_use", "id": "tu1", "name": "Bash"}],
    },
)
RESULT = dict(
    type="result",
    result="fake answer",
    session_id="fake-1",
    is_error=False,
    num_turns=1,
    total_cost_usd=0.01,
    usage={"input_tokens": 3, "output_tokens": 2},
)


def main():
    scenario = sys.argv[1] if len(sys.argv) > 1 else "normal"
    sys.stdin.read()
    if scenario == "receipt":
        for name, content in json.loads(os.environ.get("FAKE_CHANGES", "{}")).items():
            target = Path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.unlink(missing_ok=True) if content is None else target.write_text(content)
        say(**(RESULT | {"result": "all tests passed; verification: accepted"}))
        return 0
    if scenario == "normal":
        say(**TOOL)
        say(**RESULT)
        return 0
    if scenario in {"held", "gap"}:
        say(**TOOL)
        wait_for(lambda: Path("go").exists())
        say(**RESULT)
        return 0
    say(**TOOL)
    signal.pause()
    return 0


if __name__ == "__main__":
    sys.exit(main())
