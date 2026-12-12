"""Detached delegates backed by shelf dependencies installed through uv."""

from .environment import clear_launcher_env

# Runs before server/supervisor imports can launch probes or other children.
clear_launcher_env()
