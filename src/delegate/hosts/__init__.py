"""Discover native hosts; transport overrides retain supervisor scope."""

from collections.abc import Mapping
from dataclasses import dataclass

from any_agent import HostConversation, host_conversation

from delegate.discovery import modules


@dataclass(frozen=True)
class HostInfo:
    kind: str
    session_id: str
    parent_id: str
    host_session_id: str | None = None


@dataclass(frozen=True)
class Host:
    kind: str
    session_var: str
    markers: tuple[str, ...] = ()
    local_var: str = ""

    def detect(self, env: Mapping[str, str]) -> HostInfo | None:
        if not any(key in env for key in (self.session_var, self.local_var, *self.markers)):
            return None
        if not env.get(self.session_var):
            raise ValueError(f"{self.kind} host detected but {self.session_var} is missing")
        host = host_conversation(env, self.kind, env[self.session_var])
        if host is None:
            raise ValueError("host identity unavailable")
        return HostInfo(host.kind.title(), host.parent_id, host.parent_id, env.get(self.local_var))


HOSTS: tuple[Host, ...] = tuple(module.HOST for module in modules(__name__))


def detect(env: Mapping[str, str]) -> HostInfo | None:
    if parent := env.get("DELEGATE_PARENT_ID"):
        return HostInfo(env.get("DELEGATE_HOST_KIND", "Unknown"), parent, parent, env.get("DELEGATE_HOST_SESSION_ID"))
    return next((info for host in HOSTS if (info := host.detect(env))), None)


def conversation(env: Mapping[str, str], kind: str, parent_id: str) -> HostConversation | None:
    return host_conversation(env, kind, parent_id)
