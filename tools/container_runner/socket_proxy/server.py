"""Unix-socket server of the Docker socket proxy (F-001 AC-14; ADR-005 decisions 2 to 5).

One thread per connection and one request per connection: parse strictly, ask the policy, rebuild
the request and relay the daemon's answer. Denials never reach the daemon, except the read-only
ownership lookups the policy needs.
"""

from __future__ import annotations

import logging
import os
import re
import socket
import socketserver
import stat
import threading
import time
import uuid
from dataclasses import dataclass

from tools.container_runner.socket_proxy.daemon import DaemonUnavailable, Ownership, connect, read_response_head
from tools.container_runner.socket_proxy.policy import decide
from tools.container_runner.socket_proxy.pump import relay
from tools.container_runner.socket_proxy.request import HttpError, Request, error_response, read_request, \
    upstream_request

log = logging.getLogger("container_runner.socket_proxy")

DAEMON_UNREACHABLE = "docker daemon is unreachable"
_EXEC_RE = re.compile(r"(?:/v[0-9]{1,3}\.[0-9]{1,3})?/exec/(?P<id>[0-9a-f]{64})/(?:start|json)")
_LOG_PATH_RE = re.compile(r"/[A-Za-z0-9._@:/-]{0,255}")
_SEND_TIMEOUT_S = 5.0
_LINGER_S = 1.0
_REFUSED_LINGER_S = 0.1
_LINGER_MAX_BYTES = 1024 * 1024


class ProxyConfigError(ValueError):
    """Invalid proxy settings or listen path (fail fast at start-up)."""


@dataclass(frozen=True)
class ProxySettings:
    """Settings of one proxy instance; paths are Unix sockets (the proxy never listens on TCP)."""

    listen_path: str
    upstream_path: str
    mode: int = 0o660
    max_connections: int = 64
    header_timeout: float = 10.0
    daemon_timeout: float = 10.0


@dataclass
class _Outcome:
    decision: str = "deny"
    status: int | str = "-"
    reason: str = "-"


def validate_settings(settings: ProxySettings) -> None:
    """Raise ``ProxyConfigError`` unless the settings are usable and safe."""
    if not (os.path.isabs(settings.listen_path) and os.path.isabs(settings.upstream_path)):
        raise ProxyConfigError("socket paths must be absolute")
    if os.path.realpath(settings.listen_path) == os.path.realpath(settings.upstream_path):
        raise ProxyConfigError("listen and upstream sockets must differ")
    if os.path.basename(settings.listen_path) == "docker.sock":
        raise ProxyConfigError("the proxy socket must not be named docker.sock (ADR-005 decision 5)")
    if settings.mode & ~0o770:
        raise ProxyConfigError("socket mode must not grant access to others")
    if settings.max_connections < 1 or settings.header_timeout <= 0 or settings.daemon_timeout <= 0:
        raise ProxyConfigError("limits and timeouts must be positive")


class SocketProxyServer(socketserver.ThreadingUnixStreamServer):
    """Docker socket proxy; run ``serve_forever`` and stop it with ``shutdown`` and ``server_close``."""

    daemon_threads = True
    block_on_close = False

    def __init__(self, settings: ProxySettings):
        validate_settings(settings)
        self.settings = settings
        self._ownership = Ownership(settings.upstream_path, settings.daemon_timeout)
        self._slots = threading.BoundedSemaphore(settings.max_connections)
        self._active: set[socket.socket] = set()
        self._active_lock = threading.Lock()
        super().__init__(settings.listen_path, socketserver.BaseRequestHandler)

    def server_bind(self) -> None:
        """Remove a stale socket, bind and set the mode before ``listen`` (no window with other modes)."""
        _remove_stale_socket(self.settings.listen_path)
        super().server_bind()
        os.chmod(self.settings.listen_path, self.settings.mode)

    def process_request(self, request, client_address) -> None:
        """Start a connection thread, or answer 503 when the connection limit is reached."""
        if not self._slots.acquire(blocking=False):
            _send_quietly(request, error_response(503, "too many connections"))
            log.warning("socket proxy: connection refused, limit of %d reached", self.settings.max_connections)
            _close_lingering(request, _REFUSED_LINGER_S)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        """Handle one connection and free its slot."""
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def shutdown_request(self, request) -> None:
        """Close the client connection after reading what it still sends, so it can read the answer."""
        _close_lingering(request, _LINGER_S)

    def finish_request(self, request, client_address) -> None:
        """Serve the single request of a connection."""
        with self._active_lock:
            self._active.add(request)
        try:
            self._handle(request)
        finally:
            with self._active_lock:
                self._active.discard(request)

    def server_close(self) -> None:
        """Close the listener, end the open connections and remove the socket file."""
        super().server_close()
        with self._active_lock:
            active = list(self._active)
        for sock in active:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # the connection already ended
        try:
            if stat.S_ISSOCK(os.lstat(self.settings.listen_path).st_mode):
                os.unlink(self.settings.listen_path)
        except FileNotFoundError:
            pass

    def _handle(self, client: socket.socket) -> None:
        cid, started, outcome = uuid.uuid4().hex[:12], time.monotonic(), _Outcome()
        method, target = "-", ""
        try:
            request = read_request(client, self.settings.header_timeout)
            method, target = request.method, request.target
            status, reason = self._authorize(request)
            if status != 200:
                outcome.status, outcome.reason = status, reason
                _send_quietly(client, error_response(status, reason, head_only=method == "HEAD"))
                return
            outcome.decision, outcome.reason = "allow", reason
            self._forward(client, request, outcome)
        except HttpError as exc:
            outcome.status, outcome.reason = exc.status, exc.reason
            _send_quietly(client, error_response(exc.status, exc.reason))
        except OSError as exc:
            outcome.decision, outcome.reason = "error", f"client connection failed: {type(exc).__name__}"
        finally:
            log.info("socket proxy cid=%s method=%s path=%s decision=%s status=%s reason=%s duration_ms=%d",
                     cid, method, _log_path(target), outcome.decision, outcome.status, outcome.reason,
                     (time.monotonic() - started) * 1000)

    def _authorize(self, request: Request) -> tuple[int, str]:
        """Policy decision plus the exec ownership check the policy leaves to the proxy."""
        try:
            decision = decide(request.method, request.target, request.body, is_managed=self._ownership.is_managed)
            if not decision.allowed:
                return 403, decision.reason
            exec_ref = _EXEC_RE.fullmatch(request.path)
            if exec_ref and not self._ownership.exec_is_managed(exec_ref["id"]):
                return 403, "exec does not belong to a managed container"
            return 200, decision.reason
        except DaemonUnavailable:
            return 502, DAEMON_UNREACHABLE
        except Exception as exc:  # boundary: a failing ownership lookup denies (ADR-005 decision 3)
            log.warning("socket proxy: ownership check failed: %s", type(exc).__name__)
            return 403, "ownership check failed"

    def _forward(self, client: socket.socket, request: Request, outcome: _Outcome) -> None:
        try:
            upstream = connect(self.settings.upstream_path, self.settings.daemon_timeout)
        except DaemonUnavailable:
            outcome.decision, outcome.status, outcome.reason = "error", 502, DAEMON_UNREACHABLE
            _send_quietly(client, error_response(502, DAEMON_UNREACHABLE))
            return
        with upstream:
            try:
                upstream.sendall(upstream_request(request))
                status, initial = (read_response_head(upstream, self.settings.daemon_timeout)
                                   if request.upgrade else (None, b""))
            except OSError:
                outcome.decision, outcome.status, outcome.reason = "error", 502, DAEMON_UNREACHABLE
                _send_quietly(client, error_response(502, DAEMON_UNREACHABLE))
                return
            outcome.status = status if status is not None else "forwarded"
            relay(client, upstream, interactive=status == 101, initial=initial)


def _remove_stale_socket(path: str) -> None:
    """Delete a leftover socket file; refuse a non-socket file or a socket that still answers."""
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(mode):
        raise ProxyConfigError("listen path exists and is not a socket")
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.settimeout(1.0)
        probe.connect(path)
    except (ConnectionRefusedError, FileNotFoundError):
        os.unlink(path)
        return
    finally:
        probe.close()
    raise ProxyConfigError("listen socket is in use by another process")


def _send_quietly(sock: socket.socket, data: bytes) -> None:
    try:
        sock.settimeout(_SEND_TIMEOUT_S)
        sock.sendall(data)
    except OSError:
        pass  # the client is gone: nothing else to tell it


def _close_lingering(sock: socket.socket, linger_s: float) -> None:
    """Half-close, discard pending input for a bounded time, then close.

    Closing an ``AF_UNIX`` socket with unread input resets the peer, which would then lose a 4xx
    answer sent before its request was fully read.
    """
    try:
        sock.shutdown(socket.SHUT_WR)
        deadline, discarded = time.monotonic() + linger_s, 0
        while discarded < _LINGER_MAX_BYTES and (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            chunk = sock.recv(64 * 1024)
            if not chunk:
                break
            discarded += len(chunk)
    except OSError:
        pass  # timeout or peer gone: close anyway
    finally:
        sock.close()


def _log_path(target: str) -> str:
    """Request path without its query (filters may carry labels); anything unusual is masked."""
    path = target.partition("?")[0]
    return path if _LOG_PATH_RE.fullmatch(path) else "<invalid>"


__all__ = ["DAEMON_UNREACHABLE", "ProxyConfigError", "ProxySettings", "SocketProxyServer", "validate_settings"]
