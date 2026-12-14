"""Fail-open Stop guard for Claude Code and local Codex plugin hosts (stdlib only)."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path


def main() -> None:
    try:
        raw = json.load(sys.stdin)
        owner = raw["session_id"]
        if not isinstance(owner, str) or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", owner):
            return
        repeated = raw.get("stop_hook_active", False)
        if not isinstance(repeated, bool):
            return
        result = subprocess.run(  # noqa: S603 -- fixed plugin launcher; owner is a validated UUID
            ["/bin/sh", str(Path(__file__).resolve().parents[1] / "launch.sh"), "watch-check", "--owner", owner, "--json"],
            env=os.environ | {"UV_OFFLINE": "1", "UV_NO_SYNC": "1"},
            capture_output=True,
            text=True,
            timeout=0.7,
            check=False,
        )
        if result.returncode != 2:
            return
        response = json.loads(result.stdout)
        if response.get("decision") != "block" or not isinstance(response.get("reason"), str):
            return
        if repeated:
            print("WARNING: " + " ".join(response["reason"].split()), file=sys.stderr)
        else:
            print(json.dumps(response))
    except Exception:
        return


if __name__ == "__main__":
    main()
