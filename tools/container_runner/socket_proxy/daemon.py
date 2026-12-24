"""Daemon side of the Docker socket proxy: connections and read-only lookups (F-001 AC-14; ADR-005).

Every lookup opens its own connection with ``Connection: close``, a timeout and a response size cap.
A daemon that cannot be reached, times out or breaks the connection raises ``DaemonUnavailable``
(answered with 502), so a slow daemon is never reported as an unmanaged container; a 404, a missing
label or an unreadable answer reads as "not managed" or "cannot check", so the request is denied
(fail closed).
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import socket
from typing import Any
from urllib.parse import quote

from tools.container_runner.labels import MANAGED
from tools.container_runner.socket_proxy.routes import HEX64_RE, MAX_MANAGED_CONTAINERS

log = logging.getLogger("container_runner.socket_proxy")

DAEMON_UNREACHABLE = "docker daemon is unreachable"

MAX_INSPECT_BYTES = 4 * 1024 * 1024
_MAX_RESPONSE_HEAD_BYTES = 16 * 1024
_REF_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_STATUS_RE = re.compile(rb"HTTP/1\.[01] ([0-9]{3}) ")
_MANAGED_LIST = "/containers/json?all=1&filters=" + quote(json.dumps({"label": {f"{MANAGED}=1": True}}))


class DaemonUnavailable(Exception):
    """The daemon socket cannot be reached."""


def connect(path: str, timeout: float) -> socket.socket:
    """New connection to the daemon socket; raises ``DaemonUnavailable`` on failure."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect(path)
    except OSError as exc:
        sock.close()
        raise DaemonUnavailable(DAEMON_UNREACHABLE) from exc
    return sock


def read_response_head(sock: socket.socket, timeout: float) -> tuple[int | None, bytes]:
    """Read the daemon's response head; returns its status (None if unreadable) and all bytes read.

    The bytes may extend past the head (the start of a hijacked stream): the caller relays them all.
    """
    sock.settimeout(timeout)
    data = bytearray()
    while b"\r\n\r\n" not in data and len(data) < _MAX_RESPONSE_HEAD_BYTES:
        chunk = sock.recv(_MAX_RESPONSE_HEAD_BYTES)
        if not chunk:
            break
        data += chunk
    match = _STATUS_RE.match(data) if b"\r\n\r\n" in data else None
    return (int(match.group(1)) if match else None), bytes(data)


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self) -> None:
        self.sock = connect(self._path, self.timeout)


class Ownership:
    """Answers whether a container or an exec instance belongs to a ``container-runner.managed=1`` container."""

    def __init__(self, upstream_path: str, timeout: float):
        self._path = upstream_path
        self._timeout = timeout

    def is_managed(self, ref: str, *, cid: str = "-") -> bool:
        """True only if ``GET /containers/<ref>/json`` shows the label ``container-runner.managed=1``.

        ``cid`` is the correlation ID of the client request, for the log lines of the lookup.
        """
        if not _REF_RE.fullmatch(ref):
            return False
        data = _get_json(self._path, self._timeout, f"/containers/{ref}/json", cid)
        config = data.get("Config") if isinstance(data, dict) else None
        labels = config.get("Labels") if isinstance(config, dict) else None
        return isinstance(labels, dict) and labels.get(MANAGED) == "1"

    def exec_is_managed(self, exec_id: str, *, cid: str = "-") -> bool:
        """True only if the exec instance runs in a managed container (the policy checks just its format)."""
        if not HEX64_RE.fullmatch(exec_id):
            return False
        data = _get_json(self._path, self._timeout, f"/exec/{exec_id}/json", cid)
        container = data.get("ContainerID") if isinstance(data, dict) else None
        return (isinstance(container, str) and bool(HEX64_RE.fullmatch(container))
                and self.is_managed(container, cid=cid))


class CreateChecks:
    """Daemon-side checks before forwarding a ``containers/create`` the policy allowed (ADR-005 decision 4)."""

    def __init__(self, upstream_path: str, timeout: float):
        self._path = upstream_path
        self._timeout = timeout

    def deny_reason(self, image: str, *, cid: str = "-") -> str | None:
        """Why the create must be denied, or None; raises ``DaemonUnavailable`` if the daemon does not answer.

        An image that declares ``VOLUME`` would get a writable anonymous volume on the host disk, outside
        the tmpfs limits; past ``MAX_MANAGED_CONTAINERS`` the host could be exhausted by repeated creates.
        """
        info = _get_json(self._path, self._timeout, f"/images/{quote(image, safe='/:@')}/json", cid)
        config = info.get("Config") if isinstance(info, dict) else None
        if not isinstance(config, dict):
            return "image cannot be inspected"
        if config.get("Volumes"):
            return "image declares volumes"
        managed = _get_json(self._path, self._timeout, _MANAGED_LIST, cid)
        if not isinstance(managed, list):
            return "managed containers cannot be counted"
        if len(managed) >= MAX_MANAGED_CONTAINERS:
            return "too many managed containers"
        return None


def _get_json(upstream_path: str, timeout: float, path: str, cid: str) -> Any:
    """``GET path`` on a new connection; None for a non-200, oversized or unreadable answer."""
    conn = _UnixConnection(upstream_path, timeout)
    try:
        conn.request("GET", path, headers={"Connection": "close"})
        response = conn.getresponse()
        if response.status != 200:
            return None
        raw = response.read(MAX_INSPECT_BYTES + 1)
    except OSError as exc:  # before HTTPException: RemoteDisconnected is both
        log.warning("socket proxy cid=%s daemon lookup failed: %s", cid, type(exc).__name__)
        raise DaemonUnavailable("docker daemon did not answer the lookup") from exc
    except http.client.HTTPException as exc:
        log.warning("socket proxy cid=%s daemon lookup got a malformed answer: %s", cid, type(exc).__name__)
        return None
    finally:
        conn.close()
    if len(raw) > MAX_INSPECT_BYTES:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


__all__ = ["DAEMON_UNREACHABLE", "CreateChecks", "DaemonUnavailable", "Ownership", "connect", "read_response_head"]
