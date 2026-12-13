"""Complete content scans with disposable Git objects; the owner's Git state is read only."""

import hashlib
import os
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from typing import cast

from .policy import SECRET_RE
from .process import invoke
from .records import Candidate, Record

LIMIT = 128 << 20


def git(root: Path, *args: str, data: bytes | None = None, env: dict[str, str] | None = None) -> bytes:
    clean = {
        "PATH": os.defpath,
        "HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
    }
    argv = ["git", "-c", "core.fsmonitor=false", "-C", str(root), *args]
    try:
        result = invoke(subprocess.run, argv, input=data, capture_output=True, env=clean | (env or {}), timeout=30, text=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Git evidence unavailable") from exc
    if result.returncode:
        raise ValueError("Git evidence unavailable")
    return cast(bytes, result.stdout)


def base(cwd: str) -> Record:
    root = Path(os.fsdecode(git(Path(cwd), "rev-parse", "--show-toplevel")).removesuffix("\n")).resolve()
    value: Record = {"root": str(root)}
    for key, arg in (("git_dir", "--absolute-git-dir"), ("commit", "HEAD"), ("tree", "HEAD^{tree}")):
        value[key] = os.fsdecode(git(root, "rev-parse", arg)).removesuffix("\n")
    value["branch"] = git(root, "rev-parse", "--abbrev-ref", "HEAD").decode().strip()
    value["clean"] = not git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    return value


def identity(value: Record) -> str:
    return hashlib.sha256(os.fsencode(str(value["root"]) + "\0" + str(value["git_dir"]))).hexdigest()


def paths(root: Path) -> list[bytes]:
    entries = git(root, "ls-files", "--stage", "-z").split(b"\0")
    if any(e and (e.startswith(b"160000 ") or e.split(b"\t", 1)[0].split()[-1] != b"0") for e in entries):
        raise ValueError("unsupported snapshot: submodule or unresolved index")
    if any(e.startswith(b"S ") for e in git(root, "ls-files", "-t", "-z").split(b"\0")):
        raise ValueError("unsupported snapshot: sparse checkout")
    names = sorted(set(git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split(b"\0")) - {b""})
    if len(names) > 20000:
        raise ValueError("snapshot file bound exceeded")
    attrs = git(root, "check-attr", "-z", "--stdin", "filter", data=b"\0".join(names) + b"\0").split(b"\0")
    if any(v not in (b"unspecified", b"unset") for v in attrs[2::3]):
        raise ValueError("unsupported snapshot: content filter")
    return names


def read(root: Path, name: bytes) -> tuple[bytes, str] | None:
    parts = os.fsdecode(name).split("/")
    if SECRET_RE.search(str(root / os.fsdecode(name))):
        raise ValueError("unsupported snapshot: credential path")
    if any(
        p in ("", ".", "..", ".git", ".ssh", ".aws", ".codex", ".claude", ".opencode")
        or p.casefold() in ("credentials", "keychain", "tokens", "id_rsa", "id_ed25519")
        or (p.startswith(".env") and p not in (".env.example", ".env.sample"))
        for p in parts
    ):
        raise ValueError("unsupported snapshot: credential or unsafe path")
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        file = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
        with os.fdopen(file, "rb") as stream:
            mode = os.fstat(stream.fileno()).st_mode
            if not stat.S_ISREG(mode):
                raise ValueError("unsupported snapshot: nonregular file")
            data = stream.read(LIMIT + 1)
        return data, "100755" if mode & 0o111 else "100644"
    except FileNotFoundError:
        return None
    finally:
        os.close(descriptor)


def scan(root: Path, store: Path, env: dict[str, str], copy: Path | None = None) -> tuple[str, int]:
    git(store, "read-tree", "--empty", env=env)
    index = bytearray()
    total = 0
    for name in paths(root):
        item = read(root, name)
        if item is None:
            continue
        data, mode = item
        total += len(data)
        if total > LIMIT:
            raise ValueError("snapshot byte bound exceeded")
        oid = git(store, "hash-object", "-w", "--stdin", data=data, env=env).strip()
        index.extend(mode.encode() + b" " + oid + b"\t" + name + b"\0")
        if copy is not None:
            target = copy / os.fsdecode(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(int(mode, 8) & 0o777)
    git(store, "update-index", "-z", "--index-info", data=bytes(index), env=env)
    return git(store, "write-tree", env=env).decode().strip(), total


def capture(value: Record) -> Candidate:
    began = time.monotonic()
    root = Path(str(value["root"]))
    with tempfile.TemporaryDirectory(prefix="delegate-candidate-", dir="/tmp") as temporary:
        scratch = Path(temporary)
        if scratch.resolve().is_relative_to(root):
            raise ValueError("snapshot store inside checkout")
        store, copy = scratch / "objects.git", scratch / "root"
        store.mkdir(mode=0o700)
        copy.mkdir(mode=0o700)
        fmt = git(root, "rev-parse", "--show-object-format").decode().strip()
        git(store, "init", "--bare", "--quiet", "--object-format=" + fmt)
        objects = os.fsdecode(git(root, "rev-parse", "--git-path", "objects")).strip()
        env = {"GIT_ALTERNATE_OBJECT_DIRECTORIES": str((root / objects).resolve())}
        tree, size = scan(root, store, env, copy)
        if scan(root, store, env)[0] != tree or base(str(root))["commit"] != value["commit"]:
            raise ValueError("candidate changed during capture")
        changes: list[Record] = []
        raw = git(store, "diff-tree", "--no-commit-id", "--no-renames", "-r", "--raw", "-z", str(value["tree"]), tree, env=env)
        fields = raw.split(b"\0")
        for header, name in zip(fields[::2], fields[1::2], strict=False):
            old, new, _before, _after, status = header.removeprefix(b":").split()
            changes.append({"path": os.fsdecode(name), "status": status.decode(), "old_mode": old.decode(), "new_mode": new.decode()})
        elapsed = round((time.monotonic() - began) * 1000)
        return Candidate(tree=tree, object_format=fmt, captured_at=time.time(), changes=changes, bytes=size, elapsed_ms=elapsed)
