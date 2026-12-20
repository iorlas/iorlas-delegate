"""Validated per-launch context caps; only Claude has a configurable channel here."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from .harnesses import ADAPTERS

MINIMUMS = {name: adapter.context_minimum for name, adapter in ADAPTERS.items() if adapter.context_env}


def tokens(value: object) -> int:
    if isinstance(value, str) and (match := re.fullmatch(r"([0-9]+)([kKmM]?)", value)):
        value = int(match[1]) * {"": 1, "k": 1000, "m": 1_000_000}[match[2].lower()]
    if type(value) is not int or value < 1:
        raise ValueError("context must be positive integer tokens or a k/M token string")
    return value


def checked(harness: str, value: object) -> int:
    if not MINIMUMS.get(harness):
        raise ValueError("context cap unsupported harness: " + harness)
    count = tokens(value)
    if count < MINIMUMS[harness]:
        raise ValueError(f"context {harness} minimum is {MINIMUMS[harness]} tokens")
    return count


@dataclass(frozen=True)
class Caps:
    default: int | None = None
    harness: dict[str, int] = field(default_factory=dict)
    model: dict[tuple[str, str], int] = field(default_factory=dict)

    def resolve(self, harness: str, model: str) -> int | None:
        if not MINIMUMS.get(harness):
            return None
        return self.model.get((harness, model), self.harness.get(harness, self.default))


def parse(value: object, resolve: Callable[[str], tuple[str, str]]) -> Caps:
    if not isinstance(value, dict) or value.keys() - {"default", "harness", "model"}:
        raise ValueError("context must contain only default, harness and model")
    for key in ("harness", "model"):
        if not isinstance(value.get(key, {}), dict):
            raise ValueError("context " + key + " must be an object")
    default = tokens(value["default"]) if "default" in value else None
    if default is not None:
        for name in MINIMUMS:
            checked(name, default)
    harness = {name: checked(name, count) for name, count in value.get("harness", {}).items()}
    models: dict[tuple[str, str], int] = {}
    for name, count in value.get("model", {}).items():
        pair = resolve(name)
        if pair in models:
            raise ValueError("duplicate context model: " + name)
        models[pair] = checked(pair[0], count)
    return Caps(default, harness, models)
