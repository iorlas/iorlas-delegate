"""Read-only repository and bounded filesystem snapshots. No rollback or attribution."""

import os
import subprocess
from collections.abc import Mapping
from itertools import islice
from pathlib import Path
from typing import TypedDict

from .process import invoke

IGNORED = {".git", "node_modules", "__pycache__", ".venv"}
FILE_CAP = 20_000

type FileStamp = tuple[int, int] | tuple[str, tuple[int, int] | None]


class Snapshot(TypedDict, total=False):
    head: str | None
    branch: str | None
    unavailable: str | None
    files: dict[str, FileStamp]
    files_capped: bool
    files_unavailable: str | None


def snapshot(cwd: str, *, files: bool = False) -> Snapshot:
    result = _metadata(cwd)
    if files:
        try:
            root = next((p for p in (Path(cwd), *Path(cwd).parents) if (p / ".git").exists()), None)
            entries = _git_files(root, Path(cwd)) if root else _cwd_files(Path(cwd))
            bounded = list(islice(entries, FILE_CAP + 1))
            result.update(files=dict(bounded[:FILE_CAP]), files_capped=len(bounded) > FILE_CAP, files_unavailable=None)
        except (OSError, subprocess.SubprocessError) as exc:
            result.update(files={}, files_unavailable=type(exc).__name__)
    return result


def _metadata(cwd: str) -> Snapshot:
    try:
        root = next(p for p in (Path(cwd), *Path(cwd).parents) if (p / ".git").exists())
        dot = root / ".git"
        if dot.is_file():
            dot = (root / dot.read_text().strip().removeprefix("gitdir: ")).resolve()
        common = dot
        if (dot / "commondir").is_file():
            common = (dot / (dot / "commondir").read_text().strip()).resolve()
        head = (dot / "HEAD").read_text().strip()
        branch = head.removeprefix("ref: ") if head.startswith("ref: ") else ""
        if branch:
            ref = common / branch
            if ref.is_file():
                head = ref.read_text().strip()
            else:
                packed = (common / "packed-refs").read_text().splitlines() if (common / "packed-refs").exists() else []
                head = next((s.split()[0] for s in packed if s.endswith(" " + branch)), "")
        return {"head": head, "branch": branch, "unavailable": None}
    except (OSError, StopIteration) as exc:
        return {"head": None, "branch": None, "unavailable": type(exc).__name__}


def _stamp(path: Path) -> tuple[int, int]:
    stat = path.stat(follow_symlinks=False)
    return stat.st_mtime_ns, stat.st_size


def _cwd_files(cwd: Path):
    def failed(error: OSError) -> None:
        raise error

    for folder, dirs, files in os.walk(cwd, onerror=failed):
        dirs[:] = sorted(name for name in dirs if name not in IGNORED)
        for name in sorted(files):
            if name not in IGNORED:
                path = Path(folder) / name
                yield str(path.relative_to(cwd)), _stamp(path)


def _git_files(root: Path, cwd: Path):
    status = invoke(
        subprocess.run,
        [
            "git",
            "-c",
            "core.fsmonitor=false",
            "-C",
            str(root),
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--",
            str(cwd.relative_to(root)),
        ],
        env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"),
        capture_output=True,
        check=True,
        timeout=10,
    )
    records = iter(os.fsdecode(status.stdout).split("\0"))
    for record in records:
        if not record:
            continue
        state, name = record[:2], record[3:]
        names = [name, next(records)] if "R" in state or "C" in state else [name]
        for name in names:
            if not set(Path(name).parts) & IGNORED:
                path = root / name
                stamp = _stamp(path) if path.exists() or path.is_symlink() else None
                yield name, (state, stamp)


def refs_changed(before: Mapping[str, object], after: Mapping[str, object]) -> bool:
    return (
        before.get("unavailable") is None
        and after.get("unavailable") is None
        and any(before.get(key) != after.get(key) for key in ("head", "branch"))
    )


def change_problems(before: Mapping[str, object], after: Mapping[str, object]) -> list[str]:
    """Report observations without assigning blame or changing the worker outcome."""
    old_raw, new_raw = before.get("files"), after.get("files")
    old = {str(k): v for k, v in old_raw.items()} if isinstance(old_raw, dict) else dict[str, object]()
    new = {str(k): v for k, v in new_raw.items()} if isinstance(new_raw, dict) else dict[str, object]()
    paths = set(old) | set(new)
    if before.get("files_capped") or after.get("files_capped"):
        paths = set(old) & set(new)
    changed = sorted(path for path in paths if old.get(path) != new.get(path))
    if before.get("files_unavailable") or after.get("files_unavailable"):
        changed = list[str]()
    if not changed and not refs_changed(before, after):
        return []
    detail = ": " + ", ".join(changed[:5]) if changed else ""
    suffix = f" +{len(changed) - 5} more" if len(changed) > 5 else ""
    return ["files changed in the working tree during a read-only run" + detail + suffix + "; may not come from this worker"]
