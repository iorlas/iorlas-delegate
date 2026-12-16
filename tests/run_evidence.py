"""Read-only failure evidence for real supervisor tests; never include requests or environments."""

import subprocess
from pathlib import Path

from hermetic import wait_for

from delegate.registry import Registry, observation

TAIL_BYTES = 4096


def tail(path: Path) -> str:
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            stream.seek(max(0, stream.tell() - TAIL_BYTES))
            return stream.read(TAIL_BYTES).decode(errors="replace")
    except OSError as exc:
        return f"{type(exc).__name__}: {exc}"


def supervisor_exit(registry: Registry, directory: Path, proc: subprocess.Popen[str] | None = None) -> str | None:
    if proc is not None:
        code = proc.poll()
        return None if code is None else f"supervisor return code: {code}"
    try:
        state = registry.read(directory, "state.json")
        seen = observation(state["liveness"].get("supervisor"))
    except (OSError, ValueError, KeyError) as exc:
        return f"supervisor observation unavailable: {exc}"
    return f"supervisor exited: {seen} (return code unavailable: detached)" if seen in ("gone", "different_process") else None


def terminal_evidence(registry: Registry, directory: Path, proc: subprocess.Popen[str] | None = None) -> str:
    lines = [f"session: {directory.name}", supervisor_exit(registry, directory, proc) or "supervisor exit not observed"]
    if proc is not None:
        lines.append(f"supervisor return code: {proc.poll()}")
    paths = [directory / "state.json", directory / "result.json", *sorted(directory.glob("attempt-*.json"))]
    for path in paths:
        try:
            record = registry.read(directory, path.name)
            result = record["result"]
            lines.append(f"{path.name} liveness: {record['liveness']!r}")
            for key in ("outcome", "attempt_problems", "persistence_errors", "problems"):
                lines.append(f"{path.name} {key}: {result.get(key)!r}")
        except (OSError, ValueError, KeyError) as exc:
            lines.append(f"{path.name}: {type(exc).__name__}: {exc}")
    try:
        lines.append(f"activity size: {(directory / 'activity.jsonl').stat().st_size} bytes")
    except OSError as exc:
        lines.append(f"activity size: {exc}")
    for path in sorted({directory / "stderr.log", *directory.glob("*stderr*")}):
        lines.append(f"{path.name} tail: {tail(path)}")
    return "\n".join(lines)


def registry_evidence(registry: Registry) -> str:
    evidence = [terminal_evidence(registry, path.parent) for path in sorted(registry.base.glob("*/state.json"))]
    return "\n".join(evidence) or "no session state.json published"


def wait_terminal(registry: Registry, directory: Path) -> None:
    def published() -> bool:
        if (directory / "result.json").exists():
            return True
        exited = supervisor_exit(registry, directory)
        if exited:
            # Publication may race the process observation; the result is the commit marker.
            if (directory / "result.json").exists():
                return True
            raise AssertionError(exited)
        return False

    try:
        wait_for(published)
    except AssertionError as exc:
        raise AssertionError(f"{exc}\n{terminal_evidence(registry, directory)}") from exc
