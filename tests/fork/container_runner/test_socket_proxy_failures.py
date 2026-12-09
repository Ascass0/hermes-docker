# F-001: failure paths of the socket proxy server and its ownership lookups (AC-14, FM-06; ADR-005). No Docker.
import json
import logging
import re
import socket
import time

import pytest

from tests.fork.container_runner.socket_proxy_double import TIMEOUT, Env
from tests.fork.container_runner.test_socket_proxy_policy import NAME, _exec_body
from tools.container_runner.socket_proxy import server as server_module
from tools.container_runner.socket_proxy.daemon import DaemonUnavailable, Ownership

LOGGER = "container_runner.socket_proxy"
EXEC_CREATE = f"/v1.54/containers/{NAME}/exec"


@pytest.fixture
def make_env():
    created = []

    def factory(**kwargs):
        created.append(Env(**kwargs))
        return created[-1]

    yield factory
    for environment in created:
        environment.close()


def _post(target, body):
    raw = json.dumps(body).encode()
    return (f"POST {target} HTTP/1.1\r\nHost: api.moby.localhost\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(raw)}\r\n\r\n").encode() + raw


def _answer(response):
    head, _, body = response.partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), json.loads(body)["message"]


def _final_cid(caplog):
    finals = [r.getMessage() for r in caplog.records if r.name == LOGGER and "decision=" in r.getMessage()]
    assert len(finals) == 1
    return re.search(r"cid=([0-9a-f]{12})", finals[0])[1], finals[0]


def _hang(env):
    """Daemon double that accepts and never answers (until the proxy gives up)."""
    def route(conn, method, path):
        conn.settimeout(TIMEOUT)
        try:
            conn.recv(1)
        except OSError:
            pass
    env.daemon._route = route


# verifies: F-001/AC-14
def test_internal_error_answers_500_logs_the_cid_and_never_reaches_the_daemon(make_env, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    env = make_env()

    def broken(*args, **kwargs):
        raise RuntimeError("policy bug")

    monkeypatch.setattr(server_module, "decide", broken)
    assert _answer(env.exchange(_post(EXEC_CREATE, _exec_body()))) == (500, "internal proxy error")
    assert env.daemon.requests == []
    cid, final = _final_cid(caplog)
    assert "decision=error" in final and "status=500" in final
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and f"cid={cid}" in errors[0].getMessage() and errors[0].exc_info


# verifies: F-001/AC-14
def test_failing_ownership_lookup_denies_with_403_and_logs_the_cause_with_the_cid(make_env, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    env = make_env()

    def broken(ref, *, cid):
        raise ValueError("lookup bug")

    monkeypatch.setattr(env.server._ownership, "is_managed", broken)
    assert _answer(env.exchange(_post(EXEC_CREATE, _exec_body()))) == (403, "ownership check failed")
    assert env.daemon.requests == []
    cid, _ = _final_cid(caplog)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and f"cid={cid}" in warnings[0].getMessage() and "ValueError" in warnings[0].getMessage()


# verifies: F-001/FM-06
def test_ownership_lookup_timeout_answers_502_not_unmanaged(make_env, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    env = make_env(daemon_timeout=0.3)
    _hang(env)
    assert _answer(env.exchange(_post(EXEC_CREATE, _exec_body()))) == (502, "docker daemon is unreachable")
    cid, _ = _final_cid(caplog)
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and f"cid={cid}" in warnings[0]


# verifies: F-001/FM-06
def test_daemon_closing_the_ownership_lookup_answers_502(make_env):
    env = make_env()
    env.daemon._route = lambda conn, method, path: None  # closes without an answer
    assert _answer(env.exchange(_post(EXEC_CREATE, _exec_body()))) == (502, "docker daemon is unreachable")


# verifies: F-001/AC-14
def test_unknown_container_404_is_still_not_managed(make_env):
    env = make_env()
    unknown = "a" * 64
    response = env.exchange(_post(f"/v1.54/containers/{unknown}/exec", _exec_body()))
    assert _answer(response) == (403, "container is not managed")
    assert env.daemon.request_lines() == [f"GET /containers/{unknown}/json HTTP/1.1"]


# unit: tools.container_runner.socket_proxy.daemon.Ownership
def test_ownership_raises_daemon_unavailable_on_io_timeout(make_env):
    env = make_env()
    _hang(env)
    started = time.monotonic()
    with pytest.raises(DaemonUnavailable):
        Ownership(env.daemon.path, 0.2).is_managed(NAME, cid="abc")
    assert time.monotonic() - started < TIMEOUT


# unit: tools.container_runner.socket_proxy (server)
def test_connection_refused_at_the_limit_is_logged_with_a_cid(make_env, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    env = make_env(max_connections=1)
    with env.connect() as held:
        held.sendall(b"GET")
        deadline = time.monotonic() + TIMEOUT
        while len(env.server._active) != 1:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        refused = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        with refused:
            refused.settimeout(TIMEOUT)
            refused.connect(env.listen)
            refused.sendall(b"GET /version HTTP/1.1\r\nHost: x\r\n\r\n")
            assert refused.recv(64).startswith(b"HTTP/1.1 503")
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(re.search(r"cid=[0-9a-f]{12} connection refused", w) for w in warnings)
