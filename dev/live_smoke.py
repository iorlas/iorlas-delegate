#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# ///
"""Owner-run MCP smoke: real environment, logins and workers; disposable Delegate records."""

import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import NamedTuple, cast

ROOT = Path(__file__).resolve().parents[1]
VERSION = "2026-07-28"
TASKS = "io.modelcontextprotocol/tasks"
META = {"io.modelcontextprotocol/protocolVersion": VERSION, "io.modelcontextprotocol/clientCapabilities": {"extensions": {TASKS: {}}}}
BRIEF = "Reply with exactly: ok. Run no commands."
TERMINAL = {"completed", "cancelled", "failed"}
WORKER_SECONDS = 180
RPC_SECONDS = 120
REQUIRED = frozenset({"claude", "codex"})  # both must really run before a release
type Object = dict[str, object]


class CheckFailed(Exception):
    """Only fixed, safe verdicts belong in this exception."""


class Row(NamedTuple):
    harness: str
    model: str
    state: str
    seconds: float
    verdict: str


def object_value(value: object) -> Object:
    if not isinstance(value, dict):
        raise CheckFailed("invalid response")
    return cast(Object, value)


def text_content(reply: Object) -> str:
    content = reply.get("content")
    if not isinstance(content, list):
        raise CheckFailed("missing content")
    return "\n".join(str(part.get("text", "")) for part in content if isinstance(part, dict) and part.get("type") == "text")


def candidates() -> list[tuple[str, str]]:
    # The catalog is dependency-free; do not import server/routing into the script environment.
    catalog = runpy.run_path(str(ROOT / "src/delegate/catalog.py"))
    pairs = cast(dict[str, tuple[str, str]], catalog["CATALOG"])
    tiers = cast(dict[str, list[str]], catalog["TIERS"])
    return [(harness, next(alias for alias in tiers["low"] if pairs[alias][0] == harness)) for harness in ("claude", "codex")]


def readiness(listing: str, harness: str, alias: str) -> tuple[bool, str]:
    match = re.search(rf"(?:Models: |; ){re.escape(alias)} = {re.escape(harness)}/[^\n]*? \(([^)]*)\)", listing)
    if match is None:
        raise CheckFailed("model missing from listing")
    tier, separator, status = match[1].partition("; ")
    if not separator:
        raise CheckFailed("invalid model listing")
    if tier == "unavailable":
        return False, "excluded by tiers"
    if status == "ready" or status.startswith("ready; "):
        return True, "ready"
    # Never echo probe diagnostics: they can contain owner paths, URLs or credentials.
    reason = status.casefold()
    for words, label in (
        (("login", "auth", "credential"), "login unavailable"),
        (("version", "upgrade", "unsupported", "pin"), "CLI version unavailable"),
        (("not found", "not installed", "missing executable"), "CLI unavailable"),
        (("environment", "base_url", "api key"), "environment unavailable"),
    ):
        if any(word in reason for word in words):
            return False, label
    return False, "readiness unavailable"


def headline_matches(message: object, model: str) -> bool:
    if not isinstance(message, str) or len(message) > 300 or "\n" in message or "\r" in message:
        return False
    core = message.partition(" ┃ → ")[0]
    parts = core.split(" · ")
    return (
        len(parts) >= 4
        and re.fullmatch(r"(?:✅|⏹|❌|⚠️|▶|⏳) 🔭 .+", parts[0]) is not None
        and bool(parts[1])
        and re.fullmatch(r"(?:\d+s|\d+m|\d+h\d{2}m)", parts[2]) is not None
        and parts[-1] == model
    )


def task_verdict(task: Object, model: str) -> str:
    if not headline_matches(task.get("statusMessage"), model):
        return "invalid headline"
    if task.get("status") != "completed":
        return "task not completed"
    result = object_value(task.get("result"))
    if result.get("isError") is not False:
        return "worker error"
    # terminal_text wraps the answer with a session description and a transcript receipt.
    lines = text_content(result).splitlines()
    if len(lines) < 3 or not lines[-1].startswith(("full record: ", "no transcript: ")) or not "\n".join(lines[1:-1]).strip():
        return "empty answer"
    return "PASS"


def passed(rows: list[Row]) -> bool:
    # A skipped harness is a failure: 0.145.0's readiness regression showed up as "claude not ready", and a skip would have hidden it.
    done = {row.harness for row in rows if row.state == "completed" and row.verdict == "PASS"}
    return done >= REQUIRED and all(row.verdict == "PASS" for row in rows if row.state != "SKIPPED")


def table(rows: list[Row]) -> str:
    cells = [("harness", "model", "state", "seconds", "verdict")]
    cells.extend((row.harness, row.model, row.state, f"{row.seconds:.1f}", row.verdict) for row in rows)
    widths = [max(len(cell[i]) for cell in cells) for i in range(5)]
    return "\n".join("  ".join(value.ljust(width) for value, width in zip(cell, widths, strict=True)).rstrip() for cell in cells)


def stop_process(pid: int, start: str | None = None) -> None:
    # Use the project's locked stream-proc, without copying its shelf pin into script metadata.
    code = "import sys; from stream_proc import stop_pid; sys.exit(bool(stop_pid(int(sys.argv[1]), sys.argv[2] or None)))"
    command = ["uv", "run", "--project", str(ROOT), "--locked", "--no-dev", "python", "-c", code, str(pid), start or ""]
    result = subprocess.run(  # noqa: S603
        command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False
    )
    if result.returncode:
        raise CheckFailed("process cleanup failed")


class Client:
    def __init__(self, directory: Path) -> None:
        launch = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())["mcpServers"]["delegate"]
        env = os.environ.copy()
        env.update(CLAUDE_PLUGIN_ROOT=str(ROOT), DELEGATE_DATA_DIR=str(directory))
        self.proc = subprocess.Popen(  # noqa: S603
            [launch["command"], *launch["args"]],
            cwd=ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        self.sequence = 0
        self.frames: Queue[str | None] = Queue()
        self.reader = Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self) -> None:
        try:
            if self.proc.stdout is not None:
                for line in self.proc.stdout:
                    self.frames.put(line)
        except (OSError, UnicodeError):
            return  # Report transport loss through the sentinel, without logging raw output.
        finally:
            self.frames.put(None)

    def call(self, method: str, params: Object | None = None, timeout: float = RPC_SECONDS) -> Object:
        self.sequence += 1
        if self.proc.stdin is None:
            raise CheckFailed("missing stdio")
        frame = {"jsonrpc": "2.0", "id": self.sequence, "method": method, "params": {**(params or {}), "_meta": META}}
        self.proc.stdin.write(json.dumps(frame) + "\n")
        self.proc.stdin.flush()
        deadline = time.monotonic() + timeout
        while True:
            try:
                line = self.frames.get(timeout=max(0, deadline - time.monotonic()))
            except Empty as exc:
                raise CheckFailed("protocol timeout") from exc
            if line is None:
                raise CheckFailed("server exited")
            reply = object_value(json.loads(line))
            if reply.get("jsonrpc") != "2.0":
                raise CheckFailed("protocol error")
            if "id" not in reply or reply["id"] != self.sequence:
                continue  # Notifications and late replies to a timed-out poll are not this response.
            if "error" in reply:
                raise CheckFailed("protocol error")
            return object_value(reply.get("result"))

    def tool(self, name: str, arguments: Object, timeout: float = RPC_SECONDS) -> Object:
        return self.call("tools/call", {"name": name, "arguments": arguments}, timeout)

    def close(self) -> None:
        if self.proc.poll() is None:
            stop_process(self.proc.pid)  # An unreaped child cannot have its pid reused.
        self.proc.wait(timeout=10)
        self.reader.join(timeout=10)
        for pipe in (self.proc.stdin, self.proc.stdout):
            if pipe is not None:
                pipe.close()


def run_worker(client: Client, harness: str, model: str) -> Row:
    started = time.monotonic()
    deadline = started + WORKER_SECONDS
    task_id = ""
    state = "FAILED"
    verdict = "worker check failed"
    try:
        task = client.tool(
            "run", {"role": "scout", "model": model, "brief": BRIEF, "cwd": str(ROOT), "title": "live smoke"}, WORKER_SECONDS
        )
        if task.get("resultType") != "task" or not isinstance(task.get("taskId"), str):
            raise CheckFailed("task creation failed")
        task_id = str(task["taskId"])
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CheckFailed("worker timeout")
            task = client.call("tasks/get", {"taskId": task_id}, remaining)
            if not headline_matches(task.get("statusMessage"), model):
                raise CheckFailed("invalid headline")
            if task.get("status") in TERMINAL:
                state = str(task["status"])
                verdict = task_verdict(task, model)
                break
            time.sleep(min(1, max(0, deadline - time.monotonic())))
    except CheckFailed as exc:
        verdict = str(exc)
    except (OSError, ValueError, TypeError):
        verdict = "worker protocol failed"
    finally:
        if task_id and state not in TERMINAL:
            try:
                client.call("tasks/cancel", {"taskId": task_id}, 10)
            except (CheckFailed, OSError, ValueError, TypeError):
                verdict = "worker cleanup failed"
    return Row(harness, model, state, time.monotonic() - started, verdict)


def check_server(client: Client) -> list[Row]:
    init = client.call("initialize", {"protocolVersion": VERSION, "capabilities": {"extensions": {TASKS: {}}}})
    if not isinstance(init.get("serverInfo"), dict):
        raise CheckFailed("initialize failed")
    tools = client.call("tools/list").get("tools")
    expected = {"run", "sessions", "resume", "stop"}
    if not isinstance(tools, list) or len(tools) != 4 or {object_value(tool).get("name") for tool in tools} != expected:
        raise CheckFailed("tool inventory failed")
    models = client.tool("sessions", {"scope": "models"})
    if models.get("isError") is not False:
        raise CheckFailed("models listing failed")
    listing = text_content(models)
    rows = []
    for harness, model in candidates():
        try:
            ready, reason = readiness(listing, harness, model)
            rows.append(run_worker(client, harness, model) if ready else Row(harness, model, "SKIPPED", 0, reason))
        except CheckFailed as exc:
            rows.append(Row(harness, model, "FAILED", 0, str(exc)))
    return rows


def cleanup(client: Client | None, directory: Path) -> None:
    try:
        if client is not None:
            client.close()
    finally:
        # tools/call also starts a detached page listener in this isolated registry.
        saved = directory / "web.json"
        if saved.exists():
            identity = json.loads(saved.read_text())["identity"]
            stop_process(identity["pid"], identity["start"])


def main() -> int:
    rows: list[Row] = []
    with tempfile.TemporaryDirectory(prefix="delegate-live-smoke-") as temporary:
        directory = Path(temporary)
        client = None
        try:
            client = Client(directory)
            rows = check_server(client)
            if all(row.state == "SKIPPED" for row in rows):
                rows.append(Row("server", "-", "FAILED", 0, "no workers ran"))
        except CheckFailed as exc:
            rows.append(Row("server", "-", "FAILED", 0, str(exc)))
        except Exception:
            # Even exception messages can contain environment values or worker output.
            rows.append(Row("server", "-", "FAILED", 0, "smoke failed"))
        finally:
            try:
                cleanup(client, directory)
            except Exception:
                rows.append(Row("server", "-", "FAILED", 0, "cleanup failed"))
    print(table(rows))
    return 0 if passed(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
