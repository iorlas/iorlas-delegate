#!/usr/bin/env -S uv run --locked python
"""Release: dev/release.py X.Y.Z [--dry-run]. Gate, bump, changelog, PR, merge, tag, then the marketplace entry."""

import argparse
import json
import re
import subprocess
import sys
from contextlib import nullcontext
from datetime import date
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / ".claude-plugin" / "plugin.json"
CHANGELOG = ROOT / "CHANGELOG.md"
MARKET = Path.home() / "Workspaces" / "iorlas-marketplace"
MARKET_JSON = ".claude-plugin/marketplace.json"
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


def marketplace_main(dry: bool = False) -> str:
    git("-C", str(MARKET), "fetch", "origin", "main", dry=dry)
    return read("-C", str(MARKET), "show", f"origin/main:{MARKET_JSON}")


def publish_marketplace(old: str, new: str, dry: bool = False) -> None:
    git("-C", str(MARKET), "fetch", "origin", "main", dry=dry)
    with TemporaryDirectory(prefix="release-marketplace-") if not dry else nullcontext("<temporary-directory>") as tmp:
        work = Path(tmp) / "marketplace"
        args = ("-C", str(work))
        try:
            git("-C", str(MARKET), "worktree", "add", "--detach", str(work), "origin/main", dry=dry)
            if not dry:
                path = work / MARKET_JSON
                path.write_text(bump_version(path.read_text(), old, new, NAME))
            git(*args, "commit", "-m", f"{NAME} {new}", "--", MARKET_JSON, dry=dry)
            try:
                git(*args, "push", "origin", "HEAD:main", dry=dry)
            except SystemExit as exc:
                if not any(reason in str(exc) for reason in ("(non-fast-forward)", "(fetch first)")):
                    raise
                git(*args, "fetch", "origin", "main")
                git(*args, "rebase", "origin/main")
                git(*args, "push", "origin", "HEAD:main")
        finally:
            if dry or work.exists():
                git("-C", str(MARKET), "worktree", "remove", "--force", str(work), dry=dry)
    if not dry:
        plugins = json.loads(marketplace_main())["plugins"]
        if not any(p["name"] == NAME and p.get("version") == new for p in plugins):
            sys.exit(f"marketplace verification failed: origin/main entry {NAME} is not at {new}")


def update_machines(dry: bool) -> None:
    # Use the same machine-local configuration as the running console.
    sys.path.insert(0, str(ROOT / "src"))
    invoke = import_module("delegate.process").invoke
    for machine in import_module("delegate.machines").config():
        if command := machine.get("update"):
            print(f"update {machine['name']}" + (" (dry run: skipped)" if dry else ""))
            if dry:
                continue
            try:
                done = invoke(subprocess.run, ["/bin/sh", "-c", command], capture_output=True, timeout=120, check=False)
                print(f"{machine['name']}: " + ("updated" if done.returncode == 0 else "update failed"))
            except (OSError, subprocess.TimeoutExpired):
                print(f"{machine['name']}: no answer; update skipped")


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
    git("fetch", "origin", "main", dry=dry)
    read("merge-base", "--is-ancestor", "origin/main", "HEAD")
    if read("rev-parse", "HEAD") != read("ls-remote", "origin", f"refs/heads/{branch}").split("\t")[0]:
        refuse(f"push {branch} first: HEAD differs from origin/{branch}")
    old = json.loads(PLUGIN.read_text())["version"]
    market = marketplace_main(dry)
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
    publish_marketplace(old, new, dry)
    update_machines(dry)
    print("done (dry run)" if dry else f"released {new}")


if __name__ == "__main__":
    main()
