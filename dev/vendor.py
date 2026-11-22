#!/usr/bin/env python3
"""Hash-pinned shelf snapshots: sync [--shelf DIR], check [--shelf DIR].

Sources are recorded as working-tree snapshots, without tag/commit provenance.
Vendored files are copied byte for byte; never edit the delivery directly.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = ROOT / "skills/delegate/_vendor"
MANIFEST = ROOT / "dev/vendor.json"


def tree_hash(files):
    digest = hashlib.sha256()
    for rel, data in sorted(files.items()):
        digest.update(rel.encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
    return digest.hexdigest()


def dir_files(path):
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(Path(path).rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    }


def shelf_home(explicit=None):
    for candidate in (explicit, os.environ.get("SHELF_HOME"), ROOT.parent / "shelf", Path.home() / "Workspaces/shelf"):
        if candidate and (Path(candidate) / "packages/any-agent").is_dir():
            return Path(candidate)
    return None


def load():
    return json.loads(MANIFEST.read_text())


def source(shelf, name):
    return shelf / "packages" / name.replace("_", "-")


def problems(shelf=None):
    errors = []
    for entry in load():
        name = entry["name"]
        if tree_hash(dir_files(VENDOR_DIR / name)) != entry["tree_hash"]:
            errors.append(name + ": vendored tree differs from recorded hash")
        if shelf and tree_hash(dir_files(source(shelf, name) / "src" / name)) != entry["tree_hash"]:
            errors.append(name + ": shelf working tree differs from recorded hash")
    return errors


def sync(shelf):
    entries = []
    for entry in load():
        name = entry["name"]
        package = source(shelf, name)
        files = dir_files(package / "src" / name)
        if not files:
            raise ValueError("missing source: " + name)
        shutil.rmtree(VENDOR_DIR / name, ignore_errors=True)
        for rel, data in files.items():
            target = VENDOR_DIR / name / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        version = tomllib.loads((package / "pyproject.toml").read_text())["project"]["version"]
        entries.append({"name": name, "version": version, "source": "working-tree", "tree_hash": tree_hash(files)})
    MANIFEST.write_text(json.dumps(entries, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("sync", "check"))
    parser.add_argument("--shelf")
    args = parser.parse_args()
    shelf = shelf_home(args.shelf) if args.command == "sync" or args.shelf else None
    if args.command == "sync":
        if not shelf:
            parser.error("sync requires a shelf checkout")
        sync(shelf)
    errors = problems(shelf)
    for error in errors:
        print("vendor: " + error, file=sys.stderr)
    if not errors:
        print(f"vendor: ok ({len(load())} working-tree snapshots; no tag provenance)")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
