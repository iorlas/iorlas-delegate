"""Keep the launcher's Python environment private to uv."""

import os
from pathlib import Path

from child_env import scrub

from .licenses import stripped

LAUNCHER_ENV = ("UV_*", "VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT")


def without_launcher_env(env: dict[str, str]) -> dict[str, str]:
    """Preserve supervisor context while removing launcher-owned settings."""
    return scrub(env, keep=("*",), drop=LAUNCHER_ENV)


def clear_launcher_env() -> None:
    for name in os.environ.keys() - without_launcher_env(dict(os.environ)).keys():
        del os.environ[name]


def worktree_env(env: dict[str, str], cwd: str) -> dict[str, str]:
    """Trust only cwd's mise files in an owner-selected linked worktree, for this child."""
    folder = Path(cwd).resolve()
    try:
        root = next(p for p in (folder, *folder.parents) if (p / ".git").exists())
        marker = root / ".git"
        if not marker.is_file() or not marker.read_text().startswith("gitdir: "):
            return env
        dot = (root / marker.read_text().strip().removeprefix("gitdir: ")).resolve()
        common = (dot / (dot / "commondir").read_text().strip()).resolve()
        # Require Git's linked-worktree layout and backlink, not an arbitrary gitdir pointer.
        if (
            common.name != ".git"
            or not common.is_dir()
            or dot.parent != common / "worktrees"
            or Path((dot / "gitdir").read_text().strip()).resolve() != marker
        ):
            return env
        configs = [folder / name for name in ("mise.toml", ".mise.toml", ".config/mise.toml")]
        paths = [str(p) for p in configs if p.is_file() and p.resolve() == p and os.pathsep not in str(p)]
    except (OSError, StopIteration, RuntimeError):
        return env
    if paths:
        existing = env.get("MISE_TRUSTED_CONFIG_PATHS", "")
        env = dict(env, MISE_TRUSTED_CONFIG_PATHS=os.pathsep.join(filter(None, (existing, *paths))))
    return env


def worker_env(cwd: str) -> dict[str, str]:
    """Shared worker/verifier environment: remove launcher context and coordinator credentials."""
    return worktree_env(scrub(stripped(os.environ), drop=LAUNCHER_ENV), cwd)
