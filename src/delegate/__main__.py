"""Run the MCP verbs locally, with shelf's flag projection."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from verb_cli import FlagSpec, to_argparse

from . import feed, quota_refresh
from .server import VERBS, Server


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="python -m delegate", description=__doc__)
    commands = root.add_subparsers(dest="command", required=True, help="delegate verb")
    actions = commands.add_parser(
        "feed", help="pane feed and limit refresh", description="Observe sessions or refresh cached native plan limits."
    ).add_subparsers(dest="action", required=True)
    actions.add_parser("snapshot", help="read-only snapshot of all owners", description="Observe all retained sessions without writes.")
    limits = actions.add_parser("limits", help="refresh native plan limits", description="Collect native limits without inference.")
    limits.add_argument("--refresh", action="store_true", required=True, help="collect live limits at most once per five minutes")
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
            if args["action"] == "limits":
                print(quota_refresh.refresh())
                return 0
            print(json.dumps(feed.snapshot(), separators=(",", ":"), allow_nan=False))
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
