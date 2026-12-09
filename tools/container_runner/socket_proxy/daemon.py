"""Daemon side of the Docker socket proxy: connections and ownership lookups (F-001 AC-14; ADR-005).

Every lookup opens its own connection with ``Connection: close``. A daemon that cannot be reached,
times out or breaks the connection raises ``DaemonUnavailable`` (answered with 502), so a slow daemon
is never reported as an unmanaged container; a 404, a missing label or an unreadable answer reads as
"not managed", so the request is denied (fail closed).
"""

from __future__ import annotations

import http.client
import json
import logging
import re
import socket
from typing import Any

from tools.container_runner.labels import MANAGED
from tools.container_runner.socket_proxy.routes import HEX64_RE

log = logging.getLogger("container_runner.socket_proxy")

MAX_INSPECT_BYTES = 4 * 1024 * 1024
_MAX_RESPONSE_HEAD_BYTES = 16 * 1024
_REF_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_STATUS_RE = re.compile(rb"HTTP/1\.[01] ([0-9]{3}) ")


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
        raise DaemonUnavailable("docker daemon is unreachable") from exc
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
    """Answers whether a container or an exec instance belongs to a ``dockerai.managed=1`` container."""

    def __init__(self, upstream_path: str, timeout: float):
        self._path = upstream_path
        self._timeout = timeout

    def is_managed(self, ref: str, *, cid: str = "-") -> bool:
        """True only if ``GET /containers/<ref>/json`` shows the label ``dockerai.managed=1``.

        ``cid`` is the correlation ID of the client request, for the log lines of the lookup.
        """
        if not _REF_RE.fullmatch(ref):
            return False
        data = self._get_json(f"/containers/{ref}/json", cid)
        config = data.get("Config") if isinstance(data, dict) else None
        labels = config.get("Labels") if isinstance(config, dict) else None
        return isinstance(labels, dict) and labels.get(MANAGED) == "1"

    def exec_is_managed(self, exec_id: str, *, cid: str = "-") -> bool:
        """True only if the exec instance runs in a managed container (the policy checks just its format)."""
        if not HEX64_RE.fullmatch(exec_id):
            return False
        data = self._get_json(f"/exec/{exec_id}/json", cid)
        container = data.get("ContainerID") if isinstance(data, dict) else None
        return (isinstance(container, str) and bool(HEX64_RE.fullmatch(container))
                and self.is_managed(container, cid=cid))

    def _get_json(self, path: str, cid: str) -> Any:
        conn = _UnixConnection(self._path, self._timeout)
        try:
            conn.request("GET", path, headers={"Connection": "close"})
            response = conn.getresponse()
            if response.status != 200:
                return None
            raw = response.read(MAX_INSPECT_BYTES + 1)
        except OSError as exc:  # before HTTPException: RemoteDisconnected is both
            log.warning("socket proxy cid=%s ownership lookup failed: %s", cid, type(exc).__name__)
            raise DaemonUnavailable("docker daemon did not answer the ownership lookup") from exc
        except http.client.HTTPException as exc:
            log.warning("socket proxy cid=%s ownership lookup got a malformed answer: %s", cid, type(exc).__name__)
            return None
        finally:
            conn.close()
        if len(raw) > MAX_INSPECT_BYTES:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None


__all__ = ["DaemonUnavailable", "Ownership", "connect", "read_response_head"]
