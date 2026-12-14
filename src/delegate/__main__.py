"""Inspect or stop durable sessions without a server."""

import argparse
import json
import sys
import time
from collections.abc import Sequence

from .evidence import result_text, verification_text
from .registry import ANSWER, TERMINAL, Registry, owner_label
from .verification import current
from .watch import event_line, is_stuck, owner_registry, watch
from .watch_state import block_reason
from .worker import stop


def wait(session: str, timeout: float) -> int:
    """Block until the session stops moving, then print its closing answer: run this in the background to be told when a worker ends."""
    scoped, directory = Registry().locate(session)
    began = time.monotonic()
    reason = None
    while True:
        row = scoped.status(directory.name)
        if row.get("reason") and row["reason"] != reason:
            reason = row["reason"]
            print(reason, flush=True)
        if row["state"] in TERMINAL or row["state"] == "unknown":
            break
        if is_stuck(row):
            print(event_line(row, "stuck", time.time()), flush=True)
            return 1
        if timeout and time.monotonic() - began >= timeout:
            print(f"{session} still {row['state']} after {timeout:g}s" + (f" · {row['reason']}" if row.get("reason") else ""))
            return 2
        time.sleep(1)
    row = current(row)
    print(f"{session} {row['state']} {row['harness']}/{row.get('actual_model') or row['model']} · {owner_label(row)}")
    if verdict := verification_text(row):
        print(verdict)
    if closing := result_text(row):
        print(closing)
    try:
        answer = str(scoped.read(directory, "result.json")["summary"]["text"])
    except (OSError, ValueError, KeyError, TypeError):
        answer = ""
    if answer:
        print(answer[:ANSWER] + (f"\n[cut at {ANSWER} characters]" if len(answer) > ANSWER else ""))
    path = row["transcript"].get("path")
    print(f"full record: {path}" if path else f"no transcript: {row['transcript'].get('unavailable')}")
    if row["state"] in TERMINAL:
        scoped.reported(directory.name)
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
    watching = commands.add_parser("watch")
    watching.add_argument("--owner")
    watching.add_argument("--timeout", type=float, help="seconds; default 21600, or 1800 with --follow")
    watching.add_argument("--follow", action="store_true")
    watching.add_argument("--heartbeat", type=float, default=0, help="minutes; off by default, minimum 5; requires --follow")
    checking = commands.add_parser("watch-check")
    checking.add_argument("--owner")
    checking.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "watch-check":
            registry = owner_registry(args.owner)
            reason = block_reason(registry)
            if reason:
                print(json.dumps({"decision": "block", "reason": reason}) if args.json else reason)
            return 2 if reason else 0
        if args.command == "stop":
            report = stop(args.session)
            survivors = ",".join(map(str, report["survivors"])) or "none"
            print(f"survivors={survivors} uncertain={str(report['uncertain']).lower()}")
            return int(bool(report["survivors"] or report["uncertain"]))
        if args.command == "wait":
            return wait(args.session, args.timeout)
        if args.command == "watch":
            return watch(args.owner, args.timeout, follow=args.follow, heartbeat=args.heartbeat)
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
