"""Strict HTTP/1.1 request parsing of the Docker socket proxy (F-001 AC-14; ADR-005 decision 4).

The proxy never forwards client bytes. It parses the request here, failing closed on anything a
lenient parser could read differently from the daemon (framing ambiguities, obsolete syntax), the
policy validates the parsed fields, and ``upstream_request`` rebuilds a canonical request from them.
"""

from __future__ import annotations

import json
import re
import socket
import time
from dataclasses import dataclass

from tools.container_runner.socket_proxy.policy import MAX_BODY_BYTES

MAX_HEAD_BYTES = 16 * 1024
_RECV_BYTES = 16 * 1024
_METHOD_RE = re.compile(r"[A-Z]{1,16}")
_TARGET_RE = re.compile(r"/[\x21-\x7e]{0,8191}")
_TOKEN_RE = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_VALUE_RE = re.compile(r"[\x20-\x7e\t]*")
_HOST_RE = re.compile(r"[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?")
_LENGTH_RE = re.compile(r"[0-9]{1,10}")
_CHUNK_SIZE_RE = re.compile(rb"[0-9A-Fa-f]{1,8}")
_EXEC_START_RE = re.compile(r"(?:/v[0-9]{1,3}\.[0-9]{1,3})?/exec/[0-9a-f]{64}/start")
# Headers that alter framing or body interpretation and that the runner's Docker CLI never sends.
_REJECTED = frozenset({"expect", "te", "trailer", "content-encoding", "keep-alive", "proxy-connection",
                       "http2-settings"})
# Headers the proxy inspects or forwards: each may appear at most once.
_SINGLE = frozenset({"host", "user-agent", "content-type", "content-length", "transfer-encoding",
                     "connection", "upgrade"})
_CONNECTION_TOKENS = frozenset({"close", "keep-alive", "upgrade"})
_STATUS_TEXT = {400: "Bad Request", 403: "Forbidden", 408: "Request Timeout", 502: "Bad Gateway",
                503: "Service Unavailable"}


class HttpError(Exception):
    """The request cannot be accepted; ``reason`` is a fixed text that never echoes the request."""

    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status
        self.reason = reason


@dataclass(frozen=True)
class Request:
    """Fields of a parsed request; the only data that may reach the daemon."""

    method: str
    target: str
    host: str
    user_agent: str | None
    body: bytes | None
    upgrade: bool

    @property
    def path(self) -> str:
        """Target without its query."""
        return self.target.partition("?")[0]


class _Reader:
    """Buffered reads from the client under one overall deadline."""

    def __init__(self, sock: socket.socket, deadline: float):
        self._sock = sock
        self._deadline = deadline
        self._buf = bytearray()

    @property
    def pending(self) -> bool:
        return bool(self._buf)

    def until(self, marker: bytes, limit: int) -> bytes:
        """Bytes before ``marker`` (consumed); ``limit`` bounds the bytes including the marker."""
        while True:
            index = self._buf.find(marker, 0, limit)
            if index >= 0:
                data = bytes(self._buf[:index])
                del self._buf[:index + len(marker)]
                return data
            if len(self._buf) >= limit:
                raise HttpError(400, "request head or chunk line is too long")
            self._fill()

    def exactly(self, size: int) -> bytes:
        while len(self._buf) < size:
            self._fill()
        data = bytes(self._buf[:size])
        del self._buf[:size]
        return data

    def _fill(self) -> None:
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise HttpError(408, "request timed out")
        self._sock.settimeout(remaining)
        try:
            data = self._sock.recv(_RECV_BYTES)
        except TimeoutError as exc:
            raise HttpError(408, "request timed out") from exc
        if not data:
            raise HttpError(400, "incomplete request")
        self._buf += data


def read_request(sock: socket.socket, timeout: float) -> Request:
    """Read and strictly parse one request from ``sock`` within ``timeout`` seconds.

    Raises ``HttpError`` for anything malformed or ambiguous, and ``OSError`` if the client fails.
    """
    reader = _Reader(sock, time.monotonic() + timeout)
    method, target, fields = _parse_head(reader.until(b"\r\n\r\n", MAX_HEAD_BYTES))
    headers = _single_headers(fields)
    host = headers.get("host")
    if host is None or not _HOST_RE.fullmatch(host):
        raise HttpError(400, "missing or malformed Host header")
    upgrade = _wants_upgrade(headers, method, target)
    body = _read_body(reader, headers)
    if reader.pending:
        raise HttpError(400, "unexpected data after the request")
    return Request(method, target, host, headers.get("user-agent"), body, upgrade)


def _parse_head(head: bytes) -> tuple[str, str, list[tuple[str, str]]]:
    try:
        text = head.decode("ascii")
    except UnicodeDecodeError as exc:
        raise HttpError(400, "request head is not ASCII") from exc
    request_line, *lines = text.split("\r\n")
    if any(char in line for line in (request_line, *lines) for char in "\r\n\x00"):
        raise HttpError(400, "malformed line break")
    parts = request_line.split(" ")
    if len(parts) != 3:
        raise HttpError(400, "malformed request line")
    method, target, version = parts
    if not _METHOD_RE.fullmatch(method) or not _TARGET_RE.fullmatch(target):
        raise HttpError(400, "malformed request line")
    if version != "HTTP/1.1":
        raise HttpError(400, "only HTTP/1.1 is supported")
    return method, target, [_parse_field(line) for line in lines]


def _parse_field(line: str) -> tuple[str, str]:
    if line[:1] in (" ", "\t"):
        raise HttpError(400, "obsolete line folding is not allowed")
    name, sep, value = line.partition(":")
    if not sep or not _TOKEN_RE.fullmatch(name):
        raise HttpError(400, "malformed header")
    value = value.strip(" \t")
    if not _VALUE_RE.fullmatch(value):
        raise HttpError(400, "malformed header value")
    return name.lower(), value


def _single_headers(fields: list[tuple[str, str]]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for name, value in fields:
        if name in _REJECTED:
            raise HttpError(400, f"header {name} is not allowed")
        if name not in _SINGLE:
            continue
        if name in headers:
            raise HttpError(400, f"duplicate {name} header")
        headers[name] = value
    return headers


def _wants_upgrade(headers: dict[str, str], method: str, target: str) -> bool:
    tokens = {token.strip().lower() for token in headers.get("connection", "").split(",") if token.strip()}
    if not tokens <= _CONNECTION_TOKENS:
        raise HttpError(400, "unsupported Connection option")
    upgrade = headers.get("upgrade")
    if upgrade is None and "upgrade" not in tokens:
        return False
    if upgrade is None or "upgrade" not in tokens or upgrade.lower() != "tcp":
        raise HttpError(400, "malformed upgrade")
    if method != "POST" or not _EXEC_START_RE.fullmatch(target.partition("?")[0]):
        raise HttpError(400, "upgrade is not allowed for this operation")
    return True


def _read_body(reader: _Reader, headers: dict[str, str]) -> bytes | None:
    encoding, length = headers.get("transfer-encoding"), headers.get("content-length")
    if encoding is not None and length is not None:
        raise HttpError(400, "Content-Length and Transfer-Encoding together")
    if encoding is not None:
        if encoding.lower() != "chunked":
            raise HttpError(400, "unsupported Transfer-Encoding")
        return _read_chunked(reader)
    if length is None:
        return None
    if not _LENGTH_RE.fullmatch(length):
        raise HttpError(400, "malformed Content-Length")
    if int(length) > MAX_BODY_BYTES:
        raise HttpError(403, "request body is too large")
    return reader.exactly(int(length))


def _read_chunked(reader: _Reader) -> bytes:
    """Decode the whole chunked body; extensions and trailers are rejected."""
    body = bytearray()
    while True:
        line = reader.until(b"\r\n", 10)
        if not _CHUNK_SIZE_RE.fullmatch(line):
            raise HttpError(400, "malformed chunk")
        size = int(line, 16)
        if size == 0:
            break
        if len(body) + size > MAX_BODY_BYTES:
            raise HttpError(403, "request body is too large")
        body += reader.exactly(size)
        if reader.exactly(2) != b"\r\n":
            raise HttpError(400, "malformed chunk")
    if reader.until(b"\r\n", 2) != b"":
        raise HttpError(400, "chunk trailers are not allowed")
    return bytes(body)


def upstream_request(request: Request) -> bytes:
    """Canonical request for the daemon, rebuilt only from validated fields (ADR-005 decision 4)."""
    lines = [f"{request.method} {request.target} HTTP/1.1", f"Host: {request.host}"]
    if request.user_agent:
        lines.append(f"User-Agent: {request.user_agent}")
    if request.body:
        lines.append("Content-Type: application/json")
    if request.body is not None or request.method == "POST":
        lines.append(f"Content-Length: {len(request.body or b'')}")
    lines += ["Connection: Upgrade", "Upgrade: tcp"] if request.upgrade else ["Connection: close"]
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + (request.body or b"")


def error_response(status: int, message: str, *, head_only: bool = False) -> bytes:
    """JSON error response in the Engine API shape (``{"message": ...}``), closing the connection."""
    body = json.dumps({"message": message}).encode("utf-8")
    head = (f"HTTP/1.1 {status} {_STATUS_TEXT[status]}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n").encode("ascii")
    return head if head_only else head + body


__all__ = ["MAX_HEAD_BYTES", "HttpError", "Request", "error_response", "read_request", "upstream_request"]
