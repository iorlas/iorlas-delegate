"""Observe HEAD/branch without running git. No writes or rollback; no attribution."""

from pathlib import Path


def snapshot(cwd: str) -> dict[str, str | None]:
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
