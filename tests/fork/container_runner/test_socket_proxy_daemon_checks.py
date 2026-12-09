# F-001: daemon-side checks of the socket proxy before a create and the idle limit towards the daemon (AC-14,
# FM-06; ADR-005 decision 4). No Docker: a daemon double.
import logging
import time

import pytest

from tests.fork.container_runner.socket_proxy_double import TIMEOUT, Env
from tests.fork.container_runner.test_socket_proxy_failures import _answer, _hang, _post
from tests.fork.container_runner.test_socket_proxy_policy import CID, NAME, _create_body
from tools.container_runner.socket_proxy.routes import MAX_MANAGED_CONTAINERS

LOGGER = "container_runner.socket_proxy"
CREATE = f"/v1.54/containers/create?name={NAME}"
VERSION = b"GET /v1.54/version HTTP/1.1\r\nHost: api.moby.localhost\r\n\r\n"


@pytest.fixture
def make_env():
    created = []

    def factory(**kwargs):
        created.append(Env(**kwargs))
        return created[-1]

    yield factory
    for environment in created:
        environment.close()


def _creates(env):
    return [line for line in env.daemon.request_lines() if line.startswith("POST")]


def _wait_until(predicate):
    deadline = time.monotonic() + TIMEOUT
    while not predicate():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.01)


# verifies: F-001/AC-14
def test_image_that_declares_volumes_is_denied_before_the_create(make_env):
    env = make_env()
    env.daemon.image_volumes = {"/data": {}}
    assert _answer(env.exchange(_post(CREATE, _create_body()))) == (403, "image declares volumes")
    assert _creates(env) == []
    assert env.daemon.request_lines()[0].startswith("GET /images/img@sha256:")


@pytest.mark.parametrize("volumes", [None, {}])
# verifies: F-001/AC-14
def test_image_without_volumes_is_created(make_env, volumes):
    env = make_env()
    env.daemon.image_volumes = volumes
    assert env.exchange(_post(CREATE, _create_body())).startswith(b"HTTP/1.1 200")
    assert _creates(env) == [f"POST {CREATE} HTTP/1.1"]


# verifies: F-001/AC-14
def test_image_the_daemon_cannot_inspect_is_denied(make_env):
    env = make_env()
    route = env.daemon._route

    def missing_image(conn, method, path):
        if path.startswith("/images/"):
            conn.sendall(b"HTTP/1.1 404 X\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
            return None
        return route(conn, method, path)

    env.daemon._route = missing_image
    assert _answer(env.exchange(_post(CREATE, _create_body()))) == (403, "image cannot be inspected")
    assert _creates(env) == []


# verifies: F-001/FM-06
def test_daemon_not_answering_the_image_lookup_answers_502(make_env):
    env = make_env()
    env.daemon._route = lambda conn, method, path: None  # closes without an answer
    assert _answer(env.exchange(_post(CREATE, _create_body()))) == (502, "docker daemon is unreachable")
    assert _creates(env) == []


# verifies: F-001/AC-14
def test_create_is_allowed_below_the_managed_container_ceiling(make_env):
    env = make_env()
    env.daemon.managed_count = MAX_MANAGED_CONTAINERS - 1
    assert env.exchange(_post(CREATE, _create_body())).startswith(b"HTTP/1.1 200")
    assert len(_creates(env)) == 1


@pytest.mark.parametrize("count", [MAX_MANAGED_CONTAINERS, MAX_MANAGED_CONTAINERS + 5])
# verifies: F-001/AC-14
def test_create_is_denied_at_and_above_the_managed_container_ceiling(make_env, count):
    env = make_env()
    env.daemon.managed_count = count
    assert _answer(env.exchange(_post(CREATE, _create_body()))) == (403, "too many managed containers")
    assert _creates(env) == []
    assert any(line.startswith("GET /containers/json?all=1&filters=") for line in env.daemon.request_lines())


# verifies: F-001/FM-06
def test_daemon_hanging_on_a_plain_answer_gets_502_and_frees_the_slot(make_env, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    env = make_env(daemon_timeout=0.3, max_connections=1)
    route = env.daemon._route
    _hang(env)
    started = time.monotonic()
    assert _answer(env.exchange(VERSION)) == (502, "docker daemon is unreachable")
    assert time.monotonic() - started < TIMEOUT
    assert any("daemon did not answer" in r.getMessage() and "cid=" in r.getMessage() for r in caplog.records)
    _wait_until(lambda: env.server._slots._value == 1)  # released after the lingering close
    env.daemon._route = route
    assert env.exchange(VERSION).startswith(b"HTTP/1.1 200")


# verifies: F-001/FM-06
def test_daemon_going_idle_mid_answer_closes_the_connection(make_env, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    env = make_env(daemon_timeout=0.3)

    def stalls(conn, method, path):
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\n12345")
        conn.recv(1)  # never sends the rest until the proxy gives up

    env.daemon._route = stalls
    response = env.exchange(VERSION)
    assert response.startswith(b"HTTP/1.1 200") and response.endswith(b"12345")
    _wait_until(lambda: any("went idle" in r.getMessage() for r in caplog.records))  # logged after the close


# verifies: F-001/AC-14
def test_wait_is_not_cut_by_the_daemon_idle_limit(make_env):
    env = make_env(daemon_timeout=0.2)
    request = (f"POST /v1.54/containers/{CID}/wait?condition=next-exit HTTP/1.1\r\nHost: api.moby.localhost\r\n"
               "Content-Length: 0\r\n\r\n").encode()
    with env.connect() as client:
        client.sendall(request)
        _wait_until(lambda: any("/wait" in line for line in env.daemon.request_lines()))
        time.sleep(0.6)
        assert len(env.server._active) == 1 and not env.daemon.hangup.is_set()
        client.settimeout(0.3)
        with pytest.raises(TimeoutError):
            client.recv(1)  # still waiting: nothing was answered or closed
    assert env.daemon.hangup.wait(TIMEOUT)


# unit: tools.container_runner.socket_proxy.server (injectable create checks)
def test_create_checks_are_injectable(make_env):
    env = make_env()
    seen = []

    class Checks:
        def deny_reason(self, image, *, cid):
            seen.append(image)
            return "image declares volumes"

    env.server._create_checks = Checks()
    assert _answer(env.exchange(_post(CREATE, _create_body()))) == (403, "image declares volumes")
    assert seen == [_create_body()["Image"]] and env.daemon.requests == []
