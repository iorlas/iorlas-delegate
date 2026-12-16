"""Machine-wide provider slots: the supervisor holds `.lock`, its worker holds `.held` (see hold.py), a slot is free only when both are."""

import fcntl
import time
from dataclasses import asdict
from pathlib import Path
from typing import IO

from . import ledger, routes, routing
from .registry import _MUTEX, Registry, Request


class Slots:
    def __init__(self, registry: Registry, directory: Path) -> None:
        self.registry, self.directory = registry, directory
        self.providers = routing.settings()[2]
        self.provider: tuple[str, int] | None = None
        self.stream: IO[bytes] | None = None
        self.error = ""
        self.request: Request | None = None

    @property
    def held(self) -> Path | None:
        return None if self.stream is None else Path(self.stream.name).with_suffix(".held")

    def close(self) -> None:
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.provider = None

    def acquire(self, request: Request) -> bool:
        queued = False
        while True:
            with _MUTEX, ledger.locked(self.registry), self.registry.lock(self.directory):
                state = self.registry.read(self.directory, "state.json")
                if state["liveness"].get("stop_requested"):
                    return False
                try:
                    request = routes.admission(self.registry, request, state)
                except ValueError as exc:
                    self.error = str(exc)
                    self.close()
                    return False
                provider = self.providers.get((request.harness, request.model))
                if provider != self.provider:
                    self.close()
                if provider is None or self.stream is not None or self.try_slots(*provider):
                    try:
                        ledger.admit(self.registry, request, state)
                    except ValueError as exc:
                        self.error = str(exc)
                        state["liveness"].update(reason=self.error, updated_at=time.time())
                        self.registry.put(self.directory, "state.json", state)
                        self.close()
                        return False
                    self.provider = provider
                    self.request = request
                    state["liveness"].update(reason=None, started_at=state["liveness"].get("started_at") or time.time())
                    self.registry.put(self.directory, "request.json", asdict(request))
                    self.registry.put(self.directory, "state.json", state)
                    return True
                if not queued:
                    name, count = provider
                    state["liveness"].update(reason=f"queued: provider {name} busy ({count} of {count})", updated_at=time.time())
                    self.registry.put(self.directory, "state.json", state)
                    queued = True
            time.sleep(0.1)

    def try_slots(self, name: str, count: int) -> bool:
        base = self.registry.safe(self.registry.root / "limits")
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        for slot in range(count):
            stream = self.registry.safe(base / f"{name}.{slot}.lock").open("ab")
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.registry.safe(base / f"{name}.{slot}.held").open("ab") as worker:  # a surviving worker keeps the slot
                    fcntl.flock(worker, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                stream.close()
                continue
            except BaseException:
                stream.close()
                raise
            self.stream = stream
            return True
        return False
