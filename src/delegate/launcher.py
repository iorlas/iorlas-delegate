"""Read-time host conversation titles; native discovery belongs to shelf."""

import os

from any_agent import host_conversation

from .records import Session


def launcher_name(row: Session) -> str | None:
    try:
        host = host_conversation(os.environ, row.get("host", "").lower(), row.get("parent_id", ""))
        return host.title if host else None
    except (OSError, ValueError):
        return None
