# F-001: Docker daemon double and proxy harness for the socket proxy server tests (AC-14). No Docker.
import json
import os
import select
import shutil
import socket
import tempfile
import threading

from tests.fork.container_runner.test_socket_proxy_policy import CID, EID, NAME
from tools.container_runner.socket_proxy.server import ProxySettings, SocketProxyServer

TIMEOUT = 5.0
UNMANAGED = "d" * 64
OTHER_EID = "f" * 64
UPGRADED = b"HTTP/1.1 101 UPGRADED\r\nContent-Type: application/vnd.docker.raw-stream\r\n" + \
    b"Connection: Upgrade\r\nUpgrade: tcp\r\n\r\n"


class FakeDaemon:
    """Docker daemon double on a Unix socket: records every request and answers from templates."""

    def __init__(self, path, on_upgrade=None):
        self.path = path
        self.requests = []  # (head, body) per connection, in arrival order
        self.managed = {CID, NAME}
        self.execs = {EID: CID, OTHER_EID: UNMANAGED}
        self.on_upgrade = on_upgrade
        self.image_volumes = None  # Config.Volumes of every image
        self.managed_count = 0  # managed containers listed by GET /containers/json
        self.hangup = threading.Event()
        self._lock = threading.Lock()
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(path)
        self._listener.listen(16)
        self._listener.settimeout(0.05)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()
        self._thread.join(TIMEOUT)
        self._listener.close()

    def request_lines(self):
        with self._lock:
            return [head.split(b"\r\n", 1)[0].decode() for head, _ in self.requests]

    def _accept(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._listener.accept()
            except TimeoutError:
                continue
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        with conn:
            conn.settimeout(TIMEOUT)
            head, body = _read_http(conn)
            with self._lock:
                self.requests.append((head, body))
            method, target, _ = head.split(b"\r\n", 1)[0].decode().split(" ")
            path = target.partition("?")[0].removeprefix("/v1.54")
            self._route(conn, method, path)

    def _route(self, conn, method, path):
        parts = path.strip("/").split("/")
        if method == "GET" and parts[0] == "images" and parts[-1] == "json":
            return _respond(conn, 200, {"Config": {"Volumes": self.image_volumes}})
        if method == "GET" and parts == ["containers", "json"]:
            return _respond(conn, 200, [{"Id": f"{index:064x}"} for index in range(self.managed_count)])
        if method == "GET" and parts[0] == "containers" and len(parts) == 3:
            labels = {"container-runner.managed": "1"} if parts[1] in self.managed else {}
            exists = parts[1] in self.managed or parts[1] == UNMANAGED
            return _respond(conn, 200 if exists else 404, {"Config": {"Labels": labels}})
        if method == "GET" and parts[0] == "exec":
            container = self.execs.get(parts[1])
            return _respond(conn, 200 if container else 404, {"ContainerID": container})
        if method == "POST" and parts[0] == "exec" and self.on_upgrade:
            conn.sendall(UPGRADED)
            return self.on_upgrade(conn, self)
        if method == "POST" and parts[-1] == "wait":
            return wait_hangup(conn, self.hangup)
        return _respond(conn, 200, {"ok": True})


def _read_http(conn):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(65536)
        if not chunk:
            return data, b""
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    length = 0
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.lower() == b"content-length":
            length = int(value)
    while len(body) < length:
        body += conn.recv(65536)
    return head, body


def _respond(conn, status, obj):
    body = json.dumps(obj).encode()
    conn.sendall(f"HTTP/1.1 {status} X\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                 f"Connection: close\r\n\r\n".encode() + body)


def wait_hangup(conn, event):
    """Daemon side: block until the proxy fully closes this connection, then flag it."""
    poller = select.poll()
    poller.register(conn.fileno(), 0)
    if poller.poll(int(TIMEOUT * 1000)):
        event.set()


def echo_after_stdin(conn, daemon):
    """Read stdin until the half-close, then answer with it: output must still reach the client."""
    stdin = b""
    while chunk := conn.recv(65536):
        stdin += chunk
    conn.sendall(b"out:" + stdin)


def stream_until_hangup(conn, daemon):
    conn.sendall(b"started")
    while conn.recv(65536):
        pass
    wait_hangup(conn, daemon.hangup)


class Env:
    def __init__(self, on_upgrade=None, **settings):
        self.root = tempfile.mkdtemp(prefix="spx-", dir="/tmp")
        self.daemon = FakeDaemon(os.path.join(self.root, "d.sock"), on_upgrade)
        self.listen = os.path.join(self.root, "p.sock")
        options = {"header_timeout": 1.0, "daemon_timeout": 2.0, **settings}
        self.server = SocketProxyServer(ProxySettings(self.listen, self.daemon.path, **options))
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05},
                                        daemon=True)
        self._thread.start()

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(TIMEOUT)
        sock.connect(self.listen)
        return sock

    def exchange(self, raw):
        with self.connect() as sock:
            sock.sendall(raw if isinstance(raw, bytes) else raw.encode())
            return read_all(sock)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(TIMEOUT)
        self.daemon.close()
        shutil.rmtree(self.root, ignore_errors=True)


def read_all(sock):
    chunks = []
    while chunk := sock.recv(65536):
        chunks.append(chunk)
    return b"".join(chunks)


def recv_exactly(sock, size):
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        assert chunk, "connection closed early"
        data += chunk
    return data
