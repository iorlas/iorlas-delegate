"""Run the MCP verbs locally, with shelf's flag projection."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from verb_cli import FlagSpec, to_argparse

from . import feed, machines
from .registry import Registry
from .server import VERBS, Server
from .web import Manage


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="python -m delegate", description=__doc__)
    commands = root.add_subparsers(dest="command", required=True, help="delegate verb")
    pane = commands.add_parser("feed", help="read-only pane feed", description="Observe all retained sessions without writes.")
    pane.add_argument("action", choices=["snapshot", "tail"], help="all-owner snapshot or session activity tail")
    pane.add_argument("--session", default="", help="session ID for activity tail")
    pane.add_argument("--n", type=int, default=20, help="tail item count (maximum: 20)")
    pane.add_argument("--before", type=int, help="earlier activity byte cursor")
    pane.add_argument("--part", choices=["prompt", "answer"], default="", help="page a reader text")
    pane.add_argument("--offset", type=int, default=0, help="reader text continuation")
    pane.add_argument("--since", type=float, help="previous visit end, Unix seconds (default: last 24h)")
    pane.add_argument("--ack", default="", help="comma-separated inspected session IDs")
    pane.add_argument("--usage", default="", help="current session context_pct:estimated_cost_usd; empty fields unknown")
    pane.add_argument("--limit", action="append", default=[], help="source:kind:used_pct:reset_epoch")
    for name, (required, properties, description) in VERBS.items():
        child = commands.add_parser(name, help=description, description=description)
        for key in properties:
            if key in ("brief", "scope"):
                continue
            positional = key == "session" and name != "run"
            specs = [FlagSpec(key, "--" + key, str, False, key in required, None, key, positional=positional)]
            to_argparse(child, specs)
        if "brief" in properties:
            brief = child.add_mutually_exclusive_group(required="brief" in required)
            brief.add_argument("--brief", help="task instructions")
            brief.add_argument("--brief-file", type=Path, help="UTF-8 instructions file")
        if "scope" in properties:
            scope = child.add_mutually_exclusive_group()
            for value in cast("list[str]", properties["scope"]["enum"])[1:]:
                scope.add_argument("--" + value, dest="scope", action="store_const", const=value, help=value + " scope")
            child.add_argument("--json", action="store_true", help="print session records as JSON")
    return root


def main(argv: Sequence[str] | None = None) -> int:
    args = vars(parser().parse_args(argv))
    name, machine = args.pop("command"), args.pop("json", False)
    try:
        if name == "feed":
            if any("ssh" in machine for machine in machines.config()):
                Manage(Registry()).start()
            print(
                json.dumps(
                    feed.tail(args["session"], args["n"], args["before"], args["part"], args["offset"])
                    if args["action"] == "tail"
                    else feed.snapshot(args["since"], frozenset(args["ack"].split(",")), args["limit"], args["usage"]),
                    separators=(",", ":"),
                    allow_nan=False,
                )
            )
            return 0
        if path := args.pop("brief_file", None):
            args["brief"] = path.read_text(encoding="utf-8")
        result = Server().call(name, {k: v for k, v in args.items() if v is not None}, machine=machine)
        print(result["content"][0]["text"], file=sys.stderr if result["isError"] else sys.stdout)
        return int(result["isError"])
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"delegate: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
