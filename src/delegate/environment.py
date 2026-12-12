"""Keep the launcher's Python environment private to uv."""

import os

from child_env import scrub

LAUNCHER_ENV = ("UV_*", "VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT")


def without_launcher_env(env: dict[str, str]) -> dict[str, str]:
    """Preserve supervisor context while removing launcher-owned settings."""
    return scrub(env, keep=("*",), drop=LAUNCHER_ENV)


def clear_launcher_env() -> None:
    for name in os.environ.keys() - without_launcher_env(dict(os.environ)).keys():
        del os.environ[name]
