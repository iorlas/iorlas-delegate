"""Bounded text pages for the feed tail session reader."""

from pathlib import Path

from .activity import redact
from .records import Record
from .registry import BRIEF_REFERENCE, Registry

TEXT_PAGE = 8192
ITEM_TEXT = 16384


def text_page(text: str, offset: int) -> Record:
    text = redact(text)
    start = min(len(text), max(0, offset))
    end = start + TEXT_PAGE
    return {"text": text[start:end], "next": end if len(text) > end else None}


def prompt_page(registry: Registry, directory: Path, offset: int) -> Record:
    try:
        text = registry.file(directory, "brief.txt").read_text(encoding="utf-8")
        if text.startswith(BRIEF_REFERENCE):
            text = text.partition("\n")[2]
        return text_page(text, offset)
    except FileNotFoundError:
        return {"text": "", "next": None}
