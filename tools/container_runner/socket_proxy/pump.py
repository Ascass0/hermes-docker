"""Byte relay between the client and the daemon once a request was validated (F-001 AC-14).

Two threads, one per direction. When either side closes or fails, both sockets are shut down, so a
client that dies in the middle of an ``exec`` (killed on timeout) also ends the daemon stream; an
intermediate ``socat`` did not, which left streams open (ADR-005, hijacked connections). A client
half-close (end of stdin) is propagated as a half-close and the output keeps flowing.

Telling a half-close from a full close relies on ``POLLHUP`` on ``AF_UNIX`` stream sockets, which
Linux raises only when both directions are shut down; the proxy listens on a Unix socket only.

Inactivity limit: the server passes ``idle_timeout`` (its ``daemon_timeout``) for every answer except
``POST /exec/<id>/start`` and ``POST /containers/<id>/wait``, whose daemon side legitimately stays
silent for as long as the command or the container runs. Those two are bounded by the client (the
runner kills its ``docker`` process on timeout, which closes the relay), by ``destroy`` (removing the
container ends both streams) and by the server's connection limit.
"""

from __future__ import annotations

import select
import socket
import threading

_CHUNK_BYTES = 64 * 1024
_HANGUP_POLL_MS = 200
_JOIN_TIMEOUT_S = 5.0


class _Link:
    """Both sockets of one relay; ``close`` shuts both down once, from either thread."""

    def __init__(self, client: socket.socket, upstream: socket.socket):
        self._sockets = (client, upstream)
        self._lock = threading.Lock()
        self.closed = threading.Event()

    def close(self) -> None:
        with self._lock:
            if self.closed.is_set():
                return
            self.closed.set()
        for sock in self._sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # already shut down or reset by the peer: nothing left to close


def relay(client: socket.socket, upstream: socket.socket, *, interactive: bool, initial: bytes = b"",
          idle_timeout: float | None = None) -> bool:
    """Send ``initial`` and the daemon's bytes to the client until either side ends.

    With ``interactive`` (hijacked ``exec`` stream after ``101``) the client's bytes go to the daemon;
    otherwise any client byte ends the connection, since the request was already fully read. With
    ``idle_timeout`` a daemon silent for that long ends the relay; returns True in that case.
    """
    client.settimeout(None)
    upstream.settimeout(idle_timeout)
    timed_out = False
    link = _Link(client, upstream)
    worker = threading.Thread(target=_client_to_daemon, args=(client, upstream, link, interactive),
                              name="socket-proxy-pump", daemon=True)
    worker.start()
    try:
        if initial:
            client.sendall(initial)
        _daemon_to_client(upstream, client)
    except TimeoutError:
        timed_out = True  # only the daemon socket has a timeout
    except OSError:
        pass  # the peer went away: the shutdown below ends the other direction
    finally:
        link.close()
        worker.join(_JOIN_TIMEOUT_S)
    return timed_out


def _daemon_to_client(upstream: socket.socket, client: socket.socket) -> None:
    while data := upstream.recv(_CHUNK_BYTES):
        client.sendall(data)


def _client_to_daemon(client: socket.socket, upstream: socket.socket, link: _Link, interactive: bool) -> None:
    try:
        while data := client.recv(_CHUNK_BYTES):
            if not interactive:
                return
            upstream.sendall(data)
        if interactive:
            upstream.shutdown(socket.SHUT_WR)
        _wait_hangup(client, link.closed)
    except OSError:
        pass  # client or daemon failed: the shutdown below ends the other direction
    finally:
        link.close()


def _wait_hangup(sock: socket.socket, stop: threading.Event) -> None:
    """Block until the client fully closes (``POLLHUP``) or the relay already ended."""
    poller = select.poll()
    poller.register(sock.fileno(), 0)  # only POLLHUP, POLLERR and POLLNVAL are reported
    while not stop.is_set():
        if poller.poll(_HANGUP_POLL_MS):
            return


__all__ = ["relay"]
