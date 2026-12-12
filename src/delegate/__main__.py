"""Inspect or stop durable sessions without a server."""

import argparse
import json
import sys
import time
from collections.abc import Sequence

from .registry import TERMINAL, Registry, owner_label
from .worker import stop

ANSWER = 4000
GRACE = 5


def wait(session: str, timeout: float) -> int:
    """Block until the session stops moving, then print its closing answer: run this in the background to be told when a worker ends."""
    scoped, directory = Registry().locate(session)
    began = time.monotonic()
    doubt = 0.0
    while True:
        row = scoped.status(directory.name)
        if row["state"] in TERMINAL or row["state"] == "unknown":
            if row["state"] == "interrupted":
                doubt = doubt or time.monotonic()
                if time.monotonic() - doubt < GRACE:
                    time.sleep(1)  # a supervisor that just exited reads as interrupted until its own result lands
                    continue
            break
        if timeout and time.monotonic() - began >= timeout:
            print(f"{session} still {row['state']} after {timeout:g}s")
            return 2
        time.sleep(1)
    print(f"{session} {row['state']} {row['harness']}/{row.get('actual_model') or row['model']} · {owner_label(row)}")
    try:
        answer = str(scoped.read(directory, "result.json")["summary"]["text"])
    except (OSError, ValueError, KeyError, TypeError):
        answer = ""
    if answer:
        print(answer[:ANSWER] + (f"\n[cut at {ANSWER} characters]" if len(answer) > ANSWER else ""))
    path = row["transcript"].get("path")
    print(f"full record: {path}" if path else f"no transcript: {row['transcript'].get('unavailable')}")
    return 0 if row["state"] == "done" else 1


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
    waiting = commands.add_parser("wait")
    waiting.add_argument("session")
    waiting.add_argument("--timeout", type=float, default=0, help="seconds; 0 waits until the session ends")
    args = parser.parse_args(argv)
    try:
        if args.command == "stop":
            report = stop(args.session)
            survivors = ",".join(map(str, report["survivors"])) or "none"
            print(f"survivors={survivors} uncertain={str(report['uncertain']).lower()}")
            return int(bool(report["survivors"] or report["uncertain"]))
        if args.command == "wait":
            return wait(args.session, args.timeout)
        registry = Registry()
        records = registry.list_all() if args.all else registry.list(parent=args.parent)
        if args.json:
            print(json.dumps(records))
        else:
            print("SESSION  PARENT  STATE  HARNESS  MODEL  EFFORT  CWD")
            for row in records:
                cells = [row[key] for key in ("session_id", "parent_id", "state", "harness", "model", "effort", "cwd")]
                print("  ".join(json.dumps(cell, ensure_ascii=False)[1:-1] for cell in cells))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"delegate: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
