"""Compact fixtures for the nested persisted session record."""

import sys
from collections.abc import Mapping
from pathlib import Path
from typing import cast, get_type_hints

import hermetic  # noqa: F401

from delegate.records import Session


def login_cli(base: Path) -> Path:
    """Install a synthetic login CLI in the hermetic home; never inspect native login state."""
    executable = base / "bin" / "claude"
    executable.parent.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).with_name("fakes") / "login_cli.py"
    executable.write_text(f"#!{sys.executable}\n" + source.read_text())
    executable.chmod(0o700)
    return executable


def session_record(base: Session | None = None, **fields: object) -> Session:
    """Build or copy a fixture using flat field names; storage always has all five parts."""
    types = get_type_hints(Session)
    source = cast(Mapping[str, Mapping[str, object]], base or {})
    parts = {part: dict(source.get(part, {})) for part in types}
    if "accounting" in parts["usage"]:
        parts["usage"]["accounting"] = dict(cast(Mapping[str, object], parts["usage"]["accounting"]))
    owners = {key: part for part, kind in types.items() for key in get_type_hints(kind)}
    for key, value in fields.items():
        if key in ("usage_incomplete", "cost_usd", "cost_source"):
            accounting = cast(dict[str, object], parts["usage"].setdefault("accounting", {}))
            accounting[key] = value
        else:
            parts[owners[key]][key] = value
    return cast(Session, parts)
