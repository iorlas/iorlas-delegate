"""Deterministic subprocess fixture for the real stdio dispatcher."""

import json
import os
import select
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from hermetic import HANG_CAP

from delegate.process import invoke
from delegate.records import Record

# Load helpers without protecting the parent's disposable home, then restore its shared fixture environment.
SHARED_HOME = """import os
from unittest.mock import patch
with patch.dict(os.environ, clear=True):
    from hermetic import HANG_CAP, wait_for
"""

BOOTSTRAP = (
    SHARED_HOME
    + """
from collections.abc import Callable
from pathlib import Path

from delegate.records import Record
from delegate.server import main, Server
from delegate.registry import Registry
from any_agent.readiness import Readiness

def fake(self, request, text):
    root = Path(os.environ['FIXTURE_ROOT'])
    (root / (text + '.entered')).touch()
    wait_for(lambda: (root / (text + '.release')).exists())
    if text == 'explode':
        raise AssertionError('private exception')
    return Registry().create(request).name

with patch.object(Server, 'launch', fake), patch('delegate.web.Manage.start', return_value=''), \
     patch('delegate.harnesses.Adapter.ready', return_value=(True, '', Readiness(state='ready', executable='/x'))):
    main()
"""
)


def start(home: Path, add_cleanup: Callable[[Callable[[], None]], object], trace: bool = False, drain: bool = False):
    env = dict(os.environ, FIXTURE_ROOT=str(home), DELEGATE_TRACE="1" if trace else "0")
    env["PYTHONPATH"] += os.pathsep + str(Path(__file__).resolve().parents[1])
    bootstrap = BOOTSTRAP
    if drain:
        bootstrap = bootstrap.replace("    main()", "    import delegate.stdio\n    delegate.stdio.DRAIN_SECONDS = 0\n    main()")
    proc = invoke(
        subprocess.Popen,
        [sys.executable, "-B", "-c", bootstrap],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    def cleanup():
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=HANG_CAP)
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe:
                pipe.close()

    add_cleanup(cleanup)
    return proc


def send(proc: subprocess.Popen[str], ident: str | int, method: str, params: Record | None = None):
    if not (proc.stdin):
        raise AssertionError("missing subprocess pipe")
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": ident, "method": method, "params": params or {}}) + "\n")
    proc.stdin.flush()


def receive(proc: subprocess.Popen[str]):
    if not (proc.stdout):
        raise AssertionError("missing subprocess pipe")
    if not select.select([proc.stdout], [], [], HANG_CAP)[0]:
        raise AssertionError("stdio response timed out")
    return json.loads(proc.stdout.readline())


def run(proc: subprocess.Popen[str], ident: str | int, brief: str):
    send(proc, ident, "tools/call", {"name": "run", "arguments": {"brief": brief, "role": "scout", "model": "claude:fake"}})
