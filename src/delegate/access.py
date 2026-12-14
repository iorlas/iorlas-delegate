"""One projection of what a launch guarantees; the access floor compares these levels, never vendor flags."""

# Weakest to strongest: file writes, network, pre-execution command filter.
SCALES = (("writes", ("anywhere", "workspace", "none")), ("network", ("open", "closed")), ("command filter", ("none", "pre-exec")))
CODEX = {"danger-full-access": (0, 0, 1), "workspace-write": (1, 1, 1), "read-only": (2, 1, 1)}


def access(harness: str, write: bool, sandbox: str) -> tuple[int, ...]:
    """Pi grants none; OpenCode shells are sandboxed but unfiltered; Claude is open with a filter."""
    if harness == "codex":
        return CODEX[sandbox]
    if harness == "claude":
        return (0, 0, 1) if write else (2, 0, 1)
    return (0, 0, 0) if harness == "pi" else (1, 1, 0)


def label(harness: str, write: bool, sandbox: str) -> str:
    """Evidence for every harness; Codex's vendor sandbox name already states its level."""
    if harness == "codex":
        return sandbox
    return "/".join(scale[i] for (_, scale), i in zip(SCALES, access(harness, write, sandbox), strict=True))


def weaker(floor: tuple[int, ...], level: tuple[int, ...]) -> str:
    """Why a launch is not equal or stronger than the floor; empty when it is."""
    worse = [f"{name} {scale[b]} < {scale[a]}" for (name, scale), a, b in zip(SCALES, floor, level, strict=True) if b < a]
    if not worse:
        return ""
    return ("incomparable: " if any(b > a for a, b in zip(floor, level, strict=True)) else "weaker: ") + ", ".join(worse)
