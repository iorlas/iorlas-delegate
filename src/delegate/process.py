"""One argv-only boundary for captured commands and caller-owned child processes."""

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from typing import Concatenate, cast


def invoke[T, **P](operation: Callable[Concatenate[Sequence[str], P], T], argv: Sequence[str], /, *args: P.args, **kwargs: P.kwargs) -> T:
    """Resolve argv[0] on the child's PATH; preserve subprocess result, pipes, errors and ownership."""
    if args or kwargs.get("shell") or operation not in (subprocess.run, subprocess.Popen):
        raise ValueError("only argv-based subprocess.run/Popen with keyword options are supported")
    env = cast(Mapping[str, str] | None, kwargs.get("env"))
    cwd = os.fspath(cast(str | os.PathLike[str], kwargs.get("cwd") or os.curdir))
    path = (os.environ if env is None else env).get("PATH", os.defpath)
    path = os.pathsep.join(os.path.abspath(os.path.join(cwd, part)) for part in path.split(os.pathsep))
    target = os.path.join(cwd, argv[0]) if os.path.dirname(argv[0]) else argv[0]
    executable = shutil.which(target, path=path)
    if executable is None:
        raise FileNotFoundError(argv[0])
    return operation([os.path.abspath(executable), *argv[1:]], *args, **kwargs)
