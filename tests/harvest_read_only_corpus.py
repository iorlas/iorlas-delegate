"""Manually refresh the sanitized regression corpus from local Delegate command events.

Never print session contents. Read only request/result/activity records; retain no session identifiers.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from delegate.policy import SECRET_RE, foreign_process
from delegate.registry import Record

SENSITIVE = re.compile(
    r"token|bearer|password|secret|credential|authorization|api[_-]?key|"
    r"\b(?:sk|gh[pousr])[-_][\w-]+|[A-Za-z0-9_+/=-]{40,}",
    re.I,
)


def read(path: Path) -> Record:
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def commands(activity: Path):
    try:
        with activity.open() as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("k") == "command" and event.get("s") == "running":
                    yield event.get("t", "")
    except OSError:
        return


def harvest() -> None:
    repo = str(Path(__file__).resolve().parents[1])
    sessions = Path.home() / ".local/share/delegate/sessions"
    found: dict[str, None] = {}
    for activity in sorted(sessions.glob("*/*/activity.jsonl")):
        request = read(activity.with_name("request.json"))
        result = read(activity.with_name("result.json"))
        if request.get("role") not in {"scout", "think"} and result.get("problems") != []:
            continue
        for command in commands(activity):
            other_paths = command.replace(repo, "<repo>")
            if not command or SECRET_RE.search(command) or SENSITIVE.search(command) or "/Users/" in other_paths:
                continue
            # Keep complete commands: truncation can turn a quoted datum into an apparent path argument.
            if len(command) > 600 or foreign_process(command):
                continue
            found.setdefault(command, None)
    selected = list(found)[:300]
    if not selected:
        raise SystemExit("No eligible local command records; corpus was not replaced")
    target = Path(__file__).parent / "fixtures/read_only_corpus.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(json.dumps({"command": command}, ensure_ascii=True) + "\n" for command in selected))
    print(f"Harvested {len(selected)} unique sanitized commands")


if __name__ == "__main__":
    harvest()
