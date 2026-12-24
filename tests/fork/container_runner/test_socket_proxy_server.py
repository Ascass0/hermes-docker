# F-001: server of the Docker socket proxy (AC-14; ADR-005 decisions 2 to 5). No Docker: a daemon double.
import json
import logging
import os
import socket
import stat
import time

import pytest

from tests.fork.container_runner.socket_proxy_double import (OTHER_EID, TIMEOUT, UNMANAGED, UPGRADED, Env,
                                                              echo_after_stdin, read_all, recv_exactly,
                                                              stream_until_hangup)
from tests.fork.container_runner.test_socket_proxy_policy import CID, EID, NAME, _create_body, _exec_body
from tools.container_runner.socket_proxy.__main__ import main
from tools.container_runner.socket_proxy.policy import MAX_BODY_BYTES
from tools.container_runner.socket_proxy.server import ProxyConfigError, ProxySettings, SocketProxyServer

UA = "Docker-Client/29.3.1 (linux)"
MARKER = "SECRET-BODY-MARKER-7f3a"
VERSION = "GET /v1.54/version HTTP/1.1\r\nHost: api.moby.localhost\r\n"
EXEC_CREATE = f"POST /v1.54/containers/{NAME}/exec HTTP/1.1\r\nHost: api.moby.localhost\r\n"
UPGRADE = "Connection: Upgrade\r\nUpgrade: tcp\r\n"

MALFORMED = [
    VERSION + "X-A: a\r\n folded\r\n\r\n",
    "GET /v1.54/version HTTP/1.1\r\nHost : api.moby.localhost\r\n\r\n",
    EXEC_CREATE + "Content-Length: 2\r\nContent-Length: 2\r\n\r\n{}",
    EXEC_CREATE + "Content-Length: 2, 2\r\n\r\n{}",
    EXEC_CREATE + "Content-Length: 2\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n",
    EXEC_CREATE + "Transfer-Encoding: gzip, chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n",
    EXEC_CREATE + "Transfer-Encoding: chunked\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n",
    EXEC_CREATE + "Transfer-Encoding: chunked\r\n\r\n2;ext=1\r\n{}\r\n0\r\n\r\n",
    EXEC_CREATE + "Transfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\nX-Trailer: 1\r\n\r\n",
    EXEC_CREATE + "Transfer-Encoding: chunked\r\n\r\n-2\r\n{}\r\n0\r\n\r\n",
    EXEC_CREATE + "Expect: 100-continue\r\nContent-Length: 2\r\n\r\n{}",
    EXEC_CREATE + "Content-Encoding: gzip\r\nContent-Length: 2\r\n\r\n{}",
    EXEC_CREATE + "Content-Length: 2\r\n\r\n{}GET /v1.54/version HTTP/1.1\r\n\r\n",
    "GET /v1.54/version HTTP/1.0\r\nHost: api.moby.localhost\r\n\r\n",
    "get /v1.54/version HTTP/1.1\r\nHost: api.moby.localhost\r\n\r\n",
    "GET  /v1.54/version HTTP/1.1\r\nHost: api.moby.localhost\r\n\r\n",
    "GET /v1.54/version http/1.1\r\nHost: api.moby.localhost\r\n\r\n",
    "GET /v1.54/version HTTP/1.1\nHost: api.moby.localhost\r\n\r\n",
    "GET /v1.54/version HTTP/1.1\r\n\r\n",
    VERSION + "Connection: close, Content-Length\r\n\r\n",
    VERSION + "Host: other\r\n\r\n",
]
TOO_LARGE = [
    EXEC_CREATE + f"Content-Length: {MAX_BODY_BYTES + 1}\r\n\r\n",
    EXEC_CREATE + f"Transfer-Encoding: chunked\r\n\r\n{MAX_BODY_BYTES + 1:x}\r\n",
]
WRONG_UPGRADES = [
    f"POST /v1.54/containers/{CID}/start HTTP/1.1\r\nHost: api.moby.localhost\r\n{UPGRADE}Content-Length: 0\r\n\r\n",
    VERSION + UPGRADE + "\r\n",
    f"POST /v1.54/exec/{EID}/start HTTP/1.1\r\nHost: api.moby.localhost\r\nConnection: Upgrade\r\n"
    "Upgrade: h2c\r\nContent-Length: 2\r\n\r\n{}",
]
DENIED = [
    "POST /v1.54/images/create?fromImage=alpine HTTP/1.1\r\nHost: api.moby.localhost\r\nContent-Length: 0\r\n\r\n",
    "GET /v1.54/containers/json HTTP/1.1\r\nHost: api.moby.localhost\r\n\r\n",
    "POST /v1.54/build HTTP/1.1\r\nHost: api.moby.localhost\r\nContent-Length: 0\r\n\r\n",
]


@pytest.fixture
def env():
    environment = Env()
    yield environment
    environment.close()


@pytest.fixture
def make_env():
    created = []

    def factory(**kwargs):
        created.append(Env(**kwargs))
        return created[-1]

    yield factory
    for environment in created:
        environment.close()


def _status(response):
    return int(response.split(b" ", 2)[1])


def _message(response):
    return json.loads(response.partition(b"\r\n\r\n")[2])["message"]


def _post(target, body, extra=""):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return (f"POST {target} HTTP/1.1\r\nHost: api.moby.localhost\r\nUser-Agent: {UA}\r\n{extra}"
            f"Content-Type: application/json\r\nContent-Length: {len(raw)}\r\n\r\n").encode() + raw


def _chunked(target, body, extra=""):
    raw = json.dumps(body).encode()
    middle = len(raw) // 2
    chunks = b"".join(b"%x\r\n%s\r\n" % (len(part), part) for part in (raw[:middle], raw[middle:]))
    return (f"POST {target} HTTP/1.1\r\nHost: api.moby.localhost\r\nUser-Agent: {UA}\r\n{extra}"
            "Transfer-Encoding: chunked\r\n\r\n").encode() + chunks + b"0\r\n\r\n"


def _canonical(target, body):
    raw = json.dumps(body).encode()
    return (f"POST {target} HTTP/1.1\r\nHost: api.moby.localhost\r\nUser-Agent: {UA}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(raw)}\r\nConnection: close").encode(), raw


def _wait_until(predicate):
    deadline = time.monotonic() + TIMEOUT
    while not predicate():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.01)


# verifies: F-001/AC-14
def test_allowed_create_reaches_the_daemon_as_a_canonical_request(env):
    target = f"/v1.54/containers/create?name={NAME}"
    response = env.exchange(_post(target, _create_body(), extra="X-Smuggle: 1\r\nAccept-Encoding: gzip\r\n"))
    assert _status(response) == 200
    lookups = env.daemon.request_lines()[:2]
    assert lookups[0].startswith("GET /images/") and lookups[1].startswith("GET /containers/json?all=1&filters=")
    assert env.daemon.requests[2:] == [_canonical(target, _create_body())]


# verifies: F-001/AC-14
def test_chunked_body_is_decoded_and_forwarded_with_content_length(env):
    target = f"/v1.54/containers/{NAME}/exec"
    response = env.exchange(_chunked(target, _exec_body()))
    assert _status(response) == 200
    assert env.daemon.requests[-1] == _canonical(target, _exec_body())


# verifies: F-001/AC-14
def test_operation_on_a_managed_container_is_looked_up_then_forwarded(env):
    response = env.exchange(f"DELETE /v1.54/containers/{NAME}?force=1 HTTP/1.1\r\nHost: api.moby.localhost\r\n\r\n")
    assert _status(response) == 200
    assert env.daemon.request_lines() == [f"GET /containers/{NAME}/json HTTP/1.1",
                                          f"DELETE /v1.54/containers/{NAME}?force=1 HTTP/1.1"]


@pytest.mark.parametrize("raw", DENIED)
# verifies: F-001/AC-14
def test_denied_operation_returns_403_without_reaching_the_daemon(env, raw):
    response = env.exchange(raw)
    assert _status(response) == 403
    assert _message(response) == "operation is not allowed" or "filter" in _message(response)
    assert env.daemon.requests == []


# verifies: F-001/AC-14
def test_privileged_create_is_denied_without_reaching_the_daemon(env):
    body = _create_body()
    body["HostConfig"]["Privileged"] = True
    response = env.exchange(_post(f"/v1.54/containers/create?name={NAME}", body))
    assert (_status(response), _message(response)) == (403, "privileged containers are not allowed")
    assert env.daemon.requests == []


# verifies: F-001/AC-14
def test_unmanaged_container_is_denied_after_the_lookup_only(env):
    response = env.exchange(_post(f"/v1.54/containers/{UNMANAGED}/exec", _exec_body()))
    assert (_status(response), _message(response)) == (403, "container is not managed")
    assert env.daemon.request_lines() == [f"GET /containers/{UNMANAGED}/json HTTP/1.1"]


# verifies: F-001/AC-14
def test_exec_of_an_unmanaged_container_is_denied(env):
    response = env.exchange(f"GET /v1.54/exec/{OTHER_EID}/json HTTP/1.1\r\nHost: api.moby.localhost\r\n\r\n")
    assert _status(response) == 403
    assert env.daemon.request_lines() == [f"GET /exec/{OTHER_EID}/json HTTP/1.1",
                                          f"GET /containers/{UNMANAGED}/json HTTP/1.1"]


@pytest.mark.parametrize("raw", MALFORMED)
# verifies: F-001/AC-14
def test_ambiguous_or_obfuscated_requests_get_400_without_reaching_the_daemon(env, raw):
    response = env.exchange(raw)
    assert _status(response) == 400
    assert env.daemon.requests == []


@pytest.mark.parametrize("raw", TOO_LARGE)
# verifies: F-001/AC-14
def test_oversized_body_is_refused_before_reading_it(env, raw):
    response = env.exchange(raw)
    assert (_status(response), _message(response)) == (403, "request body is too large")
    assert env.daemon.requests == []


@pytest.mark.parametrize("raw", WRONG_UPGRADES)
# verifies: F-001/AC-14
def test_upgrade_outside_exec_start_is_refused(env, raw):
    response = env.exchange(raw)
    assert _status(response) == 400
    assert env.daemon.requests == []


# verifies: F-001/AC-14
def test_exec_start_pumps_both_ways_and_keeps_output_after_stdin_half_close(make_env):
    env = make_env(on_upgrade=echo_after_stdin)
    with env.connect() as sock:
        sock.sendall(_post(f"/v1.54/exec/{EID}/start", {"Detach": False, "Tty": False}, extra=UPGRADE))
        assert recv_exactly(sock, len(UPGRADED)) == UPGRADED
        sock.sendall(b"hello")
        sock.shutdown(socket.SHUT_WR)
        assert read_all(sock) == b"out:hello"
    head = env.daemon.requests[-1][0]
    assert head.endswith(b"\r\nConnection: Upgrade\r\nUpgrade: tcp")


# verifies: F-001/AC-14
def test_client_leaving_mid_exec_start_closes_the_daemon_stream(make_env):
    env = make_env(on_upgrade=stream_until_hangup)
    sock = env.connect()
    sock.sendall(_post(f"/v1.54/exec/{EID}/start", {"Detach": False}, extra=UPGRADE))
    assert recv_exactly(sock, len(UPGRADED) + len(b"started")) == UPGRADED + b"started"
    sock.close()
    assert env.daemon.hangup.wait(TIMEOUT)


# verifies: F-001/AC-14
def test_client_leaving_a_pending_wait_closes_the_daemon_connection(env):
    sock = env.connect()
    sock.sendall(f"POST /v1.54/containers/{CID}/wait?condition=next-exit HTTP/1.1\r\n"
                 "Host: api.moby.localhost\r\nContent-Length: 0\r\n\r\n".encode())
    _wait_until(lambda: len(env.daemon.requests) == 2)
    sock.close()
    assert env.daemon.hangup.wait(TIMEOUT)


# verifies: F-001/FM-06
def test_unreachable_daemon_answers_502(env):
    env.daemon.close()
    os.unlink(env.daemon.path)
    response = env.exchange(VERSION + "\r\n")
    assert (_status(response), _message(response)) == (502, "docker daemon is unreachable")


# unit: tools.container_runner.socket_proxy (server)
def test_listen_socket_is_created_with_mode_0660(env):
    mode = os.stat(env.listen).st_mode
    assert stat.S_ISSOCK(mode) and stat.S_IMODE(mode) == 0o660


def _wait_for_log_lines(caplog, count):
    """The proxy logs after answering, so a line may arrive after the client has read the response."""
    deadline = time.monotonic() + TIMEOUT
    while True:
        lines = [r.getMessage() for r in caplog.records if r.name == "container_runner.socket_proxy"]
        if len(lines) >= count or time.monotonic() > deadline:
            return lines
        time.sleep(0.01)


# unit: tools.container_runner.socket_proxy (server)
def test_log_line_has_no_body_or_query(env, caplog):
    caplog.set_level(logging.INFO, logger="container_runner.socket_proxy")
    body = _exec_body()
    body["Cmd"] = ["sh", "-c", MARKER]
    env.exchange(_post(f"/v1.54/containers/{NAME}/exec", body))
    privileged = _create_body()
    privileged["HostConfig"]["Privileged"] = True
    privileged["Cmd"] = [MARKER]
    env.exchange(_post(f"/v1.54/containers/create?name={NAME}", privileged))
    lines = _wait_for_log_lines(caplog, 2)
    assert len(lines) == 2 and sorted(line.split("decision=")[1].split()[0] for line in lines) == ["allow", "deny"]
    assert MARKER not in caplog.text and "name=" not in caplog.text and UA not in caplog.text


# unit: tools.container_runner.socket_proxy (server)
def test_slow_request_head_times_out_with_408(make_env):
    env = make_env(header_timeout=0.2)
    with env.connect() as sock:
        sock.sendall(VERSION.encode())
        assert _status(read_all(sock)) == 408
    assert env.daemon.requests == []


# unit: tools.container_runner.socket_proxy (server)
def test_connections_over_the_limit_get_503(make_env):
    env = make_env(max_connections=1)
    with env.connect() as held:
        held.sendall(b"GET")
        _wait_until(lambda: len(env.server._active) == 1)
        assert _status(env.exchange(VERSION + "\r\n")) == 503


# unit: tools.container_runner.socket_proxy (server)
def test_stale_socket_is_replaced_and_live_or_foreign_files_are_refused(env):
    stale = os.path.join(env.root, "stale.sock")
    leftover = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    leftover.bind(stale)
    leftover.close()
    server = SocketProxyServer(ProxySettings(stale, env.daemon.path))
    server.server_close()
    assert not os.path.exists(stale)
    with pytest.raises(ProxyConfigError, match="in use"):
        SocketProxyServer(ProxySettings(env.listen, env.daemon.path))
    regular = os.path.join(env.root, "file.sock")
    open(regular, "w").close()
    with pytest.raises(ProxyConfigError, match="not a socket"):
        SocketProxyServer(ProxySettings(regular, env.daemon.path))


# unit: tools.container_runner.socket_proxy (server)
def test_unsafe_settings_fail_fast(env):
    for listen, mode in ((os.path.join(env.root, "docker.sock"), 0o660), (os.path.join(env.root, "x.sock"), 0o666),
                         ("relative.sock", 0o660), (env.daemon.path, 0o660)):
        with pytest.raises(ProxyConfigError):
            SocketProxyServer(ProxySettings(listen, env.daemon.path, mode=mode))


# unit: tools.container_runner.socket_proxy (server)
def test_cli_refuses_a_world_accessible_socket(env):
    assert main(["--listen", os.path.join(env.root, "cli.sock"), "--upstream", env.daemon.path,
                 "--mode", "0666"]) == 2
