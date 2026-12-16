#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# ///
"""Release: dev/release.py X.Y.Z [--dry-run]. Gate, bump, changelog, PR, merge, tag, then the marketplace entry."""

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / ".claude-plugin" / "plugin.json"
CHANGELOG = ROOT / "CHANGELOG.md"
MARKET = Path.home() / "Workspaces" / "iorlas-marketplace"
MARKET_JSON = MARKET / ".claude-plugin" / "marketplace.json"
NAME = "iorlas-delegate"
SIGNATURE = "🤖 Generated with [Claude Code](https://claude.com/claude-code)"


def bump_version(text: str, old: str, new: str, name: str | None = None) -> str:
    """Replace the quoted version `old` with `new` on the one `"version"` line (of the entry `name`, if given)."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if name is None or f'"name": "{name}"' in line), len(lines))
    for i in range(start, len(lines)):
        if f'"version": "{old}"' in lines[i]:
            lines[i] = lines[i].replace(f'"version": "{old}"', f'"version": "{new}"')
            return "".join(lines)
    raise SystemExit(f"version {old} not found" + (f" in entry {name}" if name else ""))


def render_changelog(existing: str, version: str, subjects: list[str], today: str) -> str:
    """Put the entry for `version` above the older ones, under the title."""
    entry = f"## {version} - {today}\n\n" + "".join(f"- {s}\n" for s in subjects) + "\n"
    title = "# Changelog\n\n"
    return title + entry + existing.removeprefix(title)


def run(*cmd: str, cwd: Path = ROOT, dry: bool = False, mutate: bool = True) -> str:
    print("$", *cmd, "(dry run: skipped)" if dry and mutate else "")
    if dry and mutate:
        return ""
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode:
        sys.exit(f"failed ({done.returncode}): {' '.join(cmd)}\n{done.stdout}{done.stderr}")
    return done.stdout.strip()


def git(*args: str, dry: bool = False) -> str:
    return run("git", *args, dry=dry)


def read(*args: str) -> str:
    return run("git", *args, mutate=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    new, dry = args.version, args.dry_run

    def refuse(why: str) -> None:
        print(f"REFUSED: {why}") if dry else sys.exit(why)

    if not re.fullmatch(r"\d+\.\d+\.\d+", new):
        sys.exit(f"bad version {new}")
    if read("status", "--porcelain"):
        refuse("tree is not clean")
    branch = read("rev-parse", "--abbrev-ref", "HEAD")
    if branch == "main":
        refuse("release from a feature branch, not main")
    read("fetch", "origin", "main")
    read("merge-base", "--is-ancestor", "origin/main", "HEAD")
    if read("rev-parse", "HEAD") != read("ls-remote", "origin", f"refs/heads/{branch}").split("\t")[0]:
        refuse(f"push {branch} first: HEAD differs from origin/{branch}")
    old = json.loads(PLUGIN.read_text())["version"]
    market = MARKET_JSON.read_text()
    bump_version(market, old, new, NAME)  # fail before any change if the entry is not at the old version
    if f"v{new}" in read("tag", "--list"):
        sys.exit(f"tag v{new} exists")
    run("just", "release-check", dry=dry)
    run("just", "live-smoke", dry=dry)
    subjects = read("log", "--no-merges", "--format=%s", "origin/main..HEAD").splitlines()
    print(f"release {old} -> {new} from {branch}; changelog: {subjects}")
    if not dry:
        PLUGIN.write_text(bump_version(PLUGIN.read_text(), old, new))
        existing = CHANGELOG.read_text() if CHANGELOG.exists() else ""
        CHANGELOG.write_text(render_changelog(existing, new, subjects, date.today().isoformat()))
    git("add", "-A", dry=dry)
    git("commit", "-m", f"{new}", dry=dry)
    git("push", "origin", branch, dry=dry)
    body = "\n".join(f"- {s}" for s in subjects) + f"\n\n{SIGNATURE}"
    run("gh", "pr", "create", "--base", "main", "--head", branch, "--title", f"Release {new}", "--body", body, dry=dry)
    run("gh", "pr", "merge", branch, "--merge", dry=dry)
    state = "MERGED" if dry else run("gh", "pr", "view", branch, "--json", "state", "-q", ".state", mutate=False)
    if state != "MERGED":
        sys.exit(f"PR is {state}, not MERGED")
    git("fetch", "origin", "main", dry=dry)
    git("tag", f"v{new}", "origin/main", dry=dry)
    git("push", "origin", f"v{new}", dry=dry)
    if not dry:
        MARKET_JSON.write_text(bump_version(market, old, new, NAME))
    git("-C", str(MARKET), "commit", "-m", f"{NAME} {new}", "--", str(MARKET_JSON.relative_to(MARKET)), dry=dry)
    git("-C", str(MARKET), "push", dry=dry)
    print("done (dry run)" if dry else f"released {new}")


if __name__ == "__main__":
    main()
