"""Compact fixtures for the nested persisted session record."""

from collections.abc import Mapping
from typing import cast, get_type_hints

import hermetic  # noqa: F401

from delegate.records import Session


def session_record(base: Session | None = None, **fields: object) -> Session:
    """Build or copy a fixture using flat field names; storage always has all five parts."""
    types = get_type_hints(Session)
    source = cast(Mapping[str, Mapping[str, object]], base or {})
    parts = {part: dict(source.get(part, {})) for part in types}
    owners = {key: part for part, kind in types.items() for key in get_type_hints(kind)}
    for key, value in fields.items():
        parts[owners[key]][key] = value
    return cast(Session, parts)
