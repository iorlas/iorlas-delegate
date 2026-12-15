"""Import the modules in an extension package in deterministic order."""

from importlib import import_module
from pkgutil import iter_modules
from types import ModuleType


def modules(package: str) -> list[ModuleType]:
    root = import_module(package)
    return [import_module(info.name) for info in sorted(iter_modules(root.__path__, package + "."), key=lambda info: info.name)]
