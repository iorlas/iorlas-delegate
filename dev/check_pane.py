"""Run native mod tests without discovering the console's Vitest files."""

import shutil
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
claude = shutil.which("claude")
if claude is None:
    raise SystemExit("Claude Code is required for native pane tests")
with tempfile.TemporaryDirectory(prefix="delegate-pane-") as directory:
    target = Path(directory)
    for name in ("hooks", "types"):
        shutil.copytree(root / name, target / name)
    (target / ".claude-plugin").mkdir()
    shutil.copyfile(root / ".claude-plugin/plugin.json", target / ".claude-plugin/plugin.json")
    (target / "tests").mkdir()
    # Native modules accept code only; wrap the one JSON fixture in a temporary module.
    (target / "tests/fixtures").mkdir()
    for fixture in (root / "tests/fixtures").glob("pane*.json"):
        (target / "tests/fixtures" / fixture.with_suffix(".ts").name).write_text("export default " + fixture.read_text())
    for test in (root / "tests").glob("*.test.ts*"):
        shutil.copyfile(test, target / "tests" / test.name)
    shutil.copyfile(root / "tests/pane-ui.ts", target / "tests/pane-ui.ts")
    # Fixed arguments and our own temporary directory; no user command input.
    raise SystemExit(subprocess.run([claude, "plugin", "test", str(target)], check=False).returncode)  # noqa: S603
