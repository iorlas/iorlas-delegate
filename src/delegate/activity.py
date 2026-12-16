"""Activity persistence and shared redaction for stored and displayed worker text."""

from __future__ import annotations

import re
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, override

import any_agent as agent
from any_agent import events as ev
from any_agent.activity import Timeline, encode
from any_agent.command import command_exit
from any_agent.events import HarnessEvent, Msg

from .harnesses import REDACT_FORMATS
from .licenses import redact as license_redact
from .records import Record

if TYPE_CHECKING:
    from .registry import Registry

# Match sensitive names, leaving ordinary assignments and options intact.
_NAME = r"(?:[A-Za-z0-9]+[_-]+)*(?:api[_-]?key|token|secret|password|passwd|credential|key)(?:[_-][\w-]+)?"
_VALUE = r"""(?:\[REDACTED\]|"(?:\\.|[^"\\])*(?:"|$)|'[^']*(?:'|$)|[^\s;|&<>]+)"""
_INLINE = re.compile(
    rf"(?P<prefix>(?<![\w-]){_NAME}\s*=\s*|--{_NAME}(?:=|\s+)|[\"']{_NAME}[\"']\s*:\s*)(?P<value>{_VALUE})",
    re.IGNORECASE,
)
_BEARER = re.compile(r"(\b(?:Authorization\s*:\s*)?Bearer\s+)[^\s\"'\\,;]+", re.IGNORECASE)
_TOKEN = re.compile(r"(?<![\w-])(?:" + REDACT_FORMATS + r")(?![\w-])")


def redact(text: str) -> str:
    """Best-effort inline secret removal; synthetic tests only, no credential inspection."""
    text = _INLINE.sub(lambda match: match["prefix"] + "[REDACTED]", license_redact(text))
    text = _BEARER.sub(r"\1[REDACTED]", text)
    return _TOKEN.sub("[REDACTED]", text)


def redact_record(item: Record) -> Record:
    return {key: redact(value) if isinstance(value, str) else value for key, value in item.items()}


class ActivitySink(agent.NullSink):
    def __init__(self, registry: Registry, directory: Path, attempt: str, cap: int) -> None:
        self.path = registry.file(directory, "activity.jsonl")
        self.timeline = Timeline(scope=attempt + ":", output_cap=1500)
        self.cap = cap
        self.size = 0
        self.capped = False
        self.errors: list[str] = []
        self.final_text = ""
        self.mutex = threading.Lock()
        self.path.touch(mode=0o600)

    @override
    def feed(self, e: HarnessEvent) -> None:
        # Pump callbacks must never raise. Persistence trouble is carried in the result.
        with self.mutex:
            if isinstance(e, Msg) and e.final and e.text:
                self.final_text = e.text
            try:
                # Redact before shelf truncation can drop a token prefix or assignment name.
                safe = e
                if isinstance(e, ev.CmdEnd):
                    safe = replace(e, text=redact(e.text), out=redact(e.out) if e.out is not None else None)
                elif isinstance(e, (ev.Cmd, ev.Msg, ev.Think, ev.HarnessError, ev.Reconnecting, ev.WaitingForNetwork)):
                    safe = replace(e, text=redact(e.text))
                elif isinstance(e, (ev.Tool, ev.ToolEnd)):
                    safe = replace(e, arg=redact(e.arg))
                for item in self.timeline.add(safe, time.time()):
                    record = item
                    if isinstance(e, ev.CmdEnd):
                        meaning = command_exit(e.text, e.exit, e.out)
                        record = replace(item, reason=meaning.reason if meaning else None, module=meaning.module if meaning else None)
                    line = (encode(record) + "\n").encode()
                    if self.size + len(line) > self.cap:
                        self.capped = True
                        continue
                    with self.path.open("ab") as output:
                        output.write(line)
                        output.flush()
                    self.size += len(line)
            except Exception as exc:
                if not self.errors:
                    self.errors.append(str(exc))
