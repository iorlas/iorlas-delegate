"""Bounded loopback reads; remote identities never enter the local registry."""

import http.client
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import cast
from urllib.parse import urlencode

from app_dirs import config_dir

from . import machine_wire as wire
from . import upgrade
from .records import Record

REMOTE_PORT = 57392
ID = r"(?:[a-z][a-z0-9-]{0,31}~)?[0-9a-fA-F]{32}"


def config() -> list[Record]:
    path = config_dir("delegate") / "machines.json"
    if not path.exists():
        return []
    if path.stat().st_size > 16384:
        raise ValueError("machines.json too large")
    rows = json.loads(path.read_text())
    if not isinstance(rows, list) or len(rows) > 16:
        raise ValueError("machines.json: expected at most 16 machines")
    names, ports = {"local"}, set()
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) - {"name", "port", "update", "ssh", "remote_port"}
            or not isinstance(row.get("name"), str)
            or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", row["name"])
            or type(row.get("port")) is not int
            or not 1 <= row["port"] <= 65535
            or row["name"] in names
            or row["port"] in ports
            or ("update" in row and (not isinstance(row["update"], str) or not 0 < len(row["update"]) <= 4096))
        ):
            raise ValueError("machines.json: invalid or duplicate machine")
        if "ssh" in row and (not isinstance(row["ssh"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}", row["ssh"])):
            raise ValueError("machines.json: invalid ssh host")
        if "remote_port" in row and ("ssh" not in row or type(row["remote_port"]) is not int or not 1 <= row["remote_port"] <= 65535):
            raise ValueError("machines.json: invalid remote port")
        names.add(row["name"])
        ports.add(row["port"])
    return rows


def port() -> int | None:
    path = config_dir("delegate") / "console.json"
    if not path.exists():
        return None
    value = json.loads(path.read_text())
    if not isinstance(value, dict) or set(value) != {"port"} or type(value["port"]) is not int or not 1 <= value["port"] <= 65535:
        raise ValueError('console.json: expected {"port": 1..65535}')
    return value["port"]


CONNECT_SECONDS = 1.0
TOTAL_SECONDS = 12.0


def remaining(deadline: float) -> float:
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("machine deadline exceeded")
    return seconds


def read(machine: Record, path: str, *, deadline: float | None = None, rows: bool = False) -> Record:
    deadline = deadline if deadline is not None else time.monotonic() + TOTAL_SECONDS
    with closing(
        http.client.HTTPConnection("127.0.0.1", cast(int, machine["port"]), timeout=min(CONNECT_SECONDS, remaining(deadline)))
    ) as connection:
        connection.connect()
        sock = connection.sock
        if sock is None:
            raise OSError("machine connection closed")
        sock.settimeout(remaining(deadline))
        remote_port = machine.get("remote_port", REMOTE_PORT) if "ssh" in machine else machine["port"]
        connection.request("GET", path, headers={"Host": f"127.0.0.1:{remote_port}"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError("machine endpoint unavailable")
            chunks: list[bytes] = []
            size = 0
            while not response.isclosed():
                sock.settimeout(remaining(deadline))
                chunk = response.read1(min(65536, wire.BOUND + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > wire.BOUND:
                    raise ValueError("machine response too large")
    value = json.loads(b"".join(chunks))
    if not isinstance(value, dict):
        raise ValueError("expected machine object")
    if rows:
        if not isinstance(value.get("rows"), list) or len(value["rows"]) > wire.ROW_LIMIT:
            raise ValueError("machine row bound exceeded")
        return {**cast(Record, wire.sanitize({k: v for k, v in value.items() if k != "rows"})), "rows": value.get("rows")}
    return cast(Record, wire.sanitize(value))


def qualify(row: Record, name: str) -> Record:
    row = dict(row, machine=name, read_only=True, title=f"[{name}] {row['title']}")
    for key in ("session_id", "parent_id"):
        if row.get(key):
            row[key] = name + "~" + str(row[key])
    return row


def merge(local: Record, view: str) -> Record:
    configured = config()
    if not configured:
        return local
    version = ".".join(map(str, upgrade.version()))

    def fetch(machine: Record) -> tuple[Record, list[Record]]:
        status: Record = {"name": machine["name"], "version": None, "status": "no answer"}
        try:
            deadline = time.monotonic() + TOTAL_SECONDS
            ping = read(machine, "/api/ping", deadline=deadline)
            remote = ping.get("version")
            if not isinstance(remote, str) or not re.fullmatch(r"\d+\.\d+\.\d+", remote):
                raise ValueError("invalid version")
            status["version"] = remote
            if ping.get("machines") != 1:
                status["status"] = "too old"
                return status, []
            payload = read(machine, "/api/machine?" + urlencode({"view": view}), deadline=deadline, rows=True)
            rows, dropped, omitted = wire.collect(payload, view)
            status["status"] = "ok" if remote == version else "version mismatch"
            if dropped or omitted:
                status["status"] += f" · {dropped} rows dropped · {omitted} rows omitted"
            status.update(dropped=dropped, omitted=omitted)
            return status, [qualify(row, str(machine["name"])) for row in rows]
        except (OSError, ValueError, KeyError, TypeError, RecursionError, http.client.HTTPException):
            return status, []

    with ThreadPoolExecutor(max_workers=len(configured)) as pool:
        remote = list(pool.map(fetch, configured))
    statuses = [{"name": "local", "version": version, "status": "ok"}] + [s for s, _ in remote]
    return {
        **local,
        "machine_status": " · ".join(
            f"{s['name']} {s['version'] or 'unknown version'}: {s['status']}" + (" (off or idle)" if s["status"] == "no answer" else "")
            for s in statuses
        ),
        "rows": [dict(r, machine="local", title=f"[local] {r['title']}") for r in cast(list[Record], local["rows"])]
        + [r for _, rows in remote for r in rows],
        "machines": statuses,
    }


def detail(session: str, endpoint: str, query: Record) -> Record | None:
    if "~" not in session:
        return None
    name, sid = session.split("~", 1)
    if not re.fullmatch(r"[0-9a-f]{32}", sid):
        raise ValueError("invalid remote session")
    machine = next((m for m in config() if m["name"] == name), None)
    if machine is None:
        raise ValueError("unknown machine")
    payload = read(machine, endpoint + "?" + urlencode({**query, "id": sid}))
    if endpoint == "/api/session":
        return qualify(wire.session_valid(payload), name)
    if not isinstance(payload.get("items"), list) or any(
        not isinstance(item, dict)
        or not isinstance(item.get("text"), str)
        or not isinstance(item.get("kind"), str)
        or type(item.get("at")) not in {int, float}
        for item in payload["items"]
    ):
        raise ValueError("invalid machine tail")
    for key in ("prompt", "answer"):
        page = payload.get(key)
        if (
            not isinstance(page, dict)
            or not isinstance(page.get("text"), str)
            or (page.get("next") is not None and type(page["next"]) is not int)
        ):
            raise ValueError("invalid machine page")
    if payload.get("earlier") is not None and type(payload["earlier"]) is not int:
        raise ValueError("invalid machine tail cursor")
    return payload
