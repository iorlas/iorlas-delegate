"""Inspect or stop durable sessions without a server."""

import argparse
import json
import sys
from collections.abc import Sequence

from .evidence import verification_text
from .registry import Registry
from .stuck import is_stuck
from .worker import stop


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m delegate")
    commands = parser.add_subparsers(dest="command", required=True)
    sessions = commands.add_parser("sessions")
    scope = sessions.add_mutually_exclusive_group()
    scope.add_argument("--all", action="store_true")
    scope.add_argument("--parent")
    sessions.add_argument("--json", action="store_true")
    stopping = commands.add_parser("stop")
    stopping.add_argument("session")
    args = parser.parse_args(argv)
    try:
        if args.command == "stop":
            report = stop(args.session)
            survivors = ",".join(map(str, report["survivors"])) or "none"
            print(f"survivors={survivors} uncertain={str(report['uncertain']).lower()}")
            return int(bool(report["survivors"] or report["uncertain"]))
        registry = Registry()
        records = registry.list_all() if args.all else registry.list(parent=args.parent)
        if args.json:
            print(json.dumps(records))
        else:
            print("SESSION  PARENT  STATE  HARNESS  MODEL  EFFORT  CWD")
            for raw in records:
                row = raw | {"state": "stuck" if is_stuck(raw) else raw["state"]}
                cells = [row[key] for key in ("session_id", "parent_id", "state", "harness", "model", "effort", "cwd")]
                print(
                    "  ".join(json.dumps(cell, ensure_ascii=False)[1:-1] for cell in cells)
                    + ("  " + row["reason"] if row.get("reason") else "")
                    + ("  " + verification_text(row, short=True) if row.get("role") == "build" else "")
                )
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"delegate: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
