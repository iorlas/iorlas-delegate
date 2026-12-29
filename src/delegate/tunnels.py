"""One machine-local owner for SSH forwards, with durable exact process identities."""

import json
import os
import subprocess
from typing import cast

from app_dirs import config_dir
from atomic_io import atomic_write_json
from process_lock import LockHeldError, ProcessLock
from stream_proc import OwnedProcess, observe_owned, stop_pid

from . import machines
from .lanes import stripped
from .process import invoke
from .records import ProcessIdentity, Record
from .registry import identity


def argv(machine: Record) -> list[str]:
    return [
        "ssh",
        "-T",
        "-N",
        "-o",
        "RemoteCommand=none",
        "-o",
        "BatchMode=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=2",
        "-o",
        "ConnectTimeout=3",
        "-o",
        "ControlMaster=no",
        "-o",
        "ControlPath=none",
        "-L",
        f"127.0.0.1:{machine['port']}:127.0.0.1:{machine.get('remote_port', machines.REMOTE_PORT)}",
        str(machine["ssh"]),
    ]


def stop(raw: ProcessIdentity) -> None:
    owned = OwnedProcess(raw["pid"], raw["pgid"], raw["start"], raw["boot"])
    seen = observe_owned(owned).kind
    if seen in {"gone", "different_process"}:
        return
    if seen != "matching":
        raise RuntimeError("cannot stop tunnel: uncertain process identity")
    if stop_pid(owned.pid, owned.start) or observe_owned(owned).kind != "gone":
        raise RuntimeError("cannot stop tunnel: process survived")


class Owner:
    def __init__(self) -> None:
        self.path = config_dir("delegate") / "tunnels.json"
        self.lock: ProcessLock | None = None
        self.records: dict[str, Record] = {}
        self.children: dict[str, subprocess.Popen[str]] = {}

    def acquire(self) -> bool:
        if self.lock is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.lock = ProcessLock.acquire_exclusive(self.path.with_suffix(".lock"), timeout=0)
        except LockHeldError:
            return False
        try:
            saved = json.loads(self.path.read_text()) if self.path.exists() else {}
            if not isinstance(saved, dict):
                raise ValueError("invalid tunnel state")
            self.records = saved
            # A previous owner may have died before cleaning up. Never trust a PID alone.
            for record in self.records.values():
                stop(cast(ProcessIdentity, record["identity"]))
            self.records.clear()
            self.save()
        except BaseException:
            self.lock.release()
            self.lock = None
            raise
        return True

    def save(self) -> None:
        atomic_write_json(self.path, self.records)

    def remove(self, name: str) -> None:
        stop(cast(ProcessIdentity, self.records[name]["identity"]))
        if child := self.children.pop(name, None):
            child.wait(timeout=3)
        del self.records[name]
        self.save()

    def tick(self) -> None:
        configured = {str(m["name"]): argv(m) for m in machines.config() if "ssh" in m}
        if not configured and not self.path.exists():
            return
        if not self.acquire():
            return
        for name in list(self.records):
            child = self.children.get(name)
            if child is None or child.poll() is not None or self.records[name]["argv"] != configured.get(name):
                self.remove(name)
        for name, command in configured.items():
            if name in self.records:
                continue
            try:
                child = invoke(
                    subprocess.Popen,
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=stripped(os.environ),
                    start_new_session=True,
                    text=True,
                )
            except OSError:
                continue  # Missing/offline SSH is reported by the machine's ordinary "no answer" status.
            self.children[name] = child
            try:
                try:
                    who = identity(child.pid)
                except (OSError, RuntimeError):
                    if child.poll() is None:
                        raise
                    child.wait(timeout=3)
                    self.children.pop(name, None)
                    continue
                self.records[name] = {"argv": command, "identity": who}
                self.save()
            except BaseException:
                # Persist before the next launch; a failed write must not leave an untracked forward.
                if child.poll() is None:
                    stop(identity(child.pid))
                child.wait(timeout=3)
                self.children.pop(name, None)
                self.records.pop(name, None)
                raise

    def close(self) -> None:
        if self.lock is None:
            return
        try:
            for name in list(self.records):
                self.remove(name)
        finally:
            self.lock.release()
            self.lock = None
