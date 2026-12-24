# F-001: the runner reaches Docker only through the configured proxy endpoint (AC-13, FM-06; ADR-005).
import dataclasses
import subprocess
import threading

import pytest

from tools.container_runner import Contract, ContractError, contract_from_config, docker_cli, reaper
from tools.container_runner.contract import validate_docker_host
from tools.container_runner.lifecycle import Sandbox, SandboxError, create_sandbox

from tests.fork.container_runner.test_lifecycle import DIGEST, FakeCapacity, FakeDocker

HOST = "unix:///run/container-runner/proxy.sock"
BASE = {"image": DIGEST, "cpus": 1, "memory": "1g", "pids_limit": 256, "timeout_seconds": 600}
KEY = "delegation.container_runner.docker_host"


# verifies: F-001/AC-13
def test_valid_endpoint_builds_the_contract():
    assert contract_from_config({**BASE, "docker_host": HOST}).docker_host == HOST


# verifies: F-001/AC-13
@pytest.mark.parametrize("value", [None, "", 5, "tcp://proxy:2375", "ssh://user@host", "npipe:////./pipe/docker", "fd://3", "http://x"])
def test_missing_or_non_unix_endpoint_fails(value):
    with pytest.raises(ContractError, match=KEY):
        contract_from_config({**BASE, "docker_host": value})


# verifies: F-001/AC-13
def test_absent_key_fails():
    with pytest.raises(ContractError, match=KEY):
        contract_from_config(dict(BASE))


DAEMON_SOCKETS = ["unix:///var/run/docker.sock", "unix:///run/docker.sock", "unix:///run/user/1000/docker.sock",
                  "unix:///opt/x/docker.sock", "unix:///run/container-runner/../docker.sock", "unix:///a//docker.sock"]
BAD_PATHS = ["unix://proxy.sock", "unix://run/container-runner/proxy.sock", "unix:///run/../etc/proxy.sock"]


# verifies: F-001/AC-13
@pytest.mark.parametrize("value", DAEMON_SOCKETS)
def test_daemon_socket_is_rejected(value):
    with pytest.raises(ContractError, match=KEY):
        validate_docker_host(value)


# verifies: F-001/AC-13
@pytest.mark.parametrize("value", BAD_PATHS)
def test_relative_or_dotdot_path_is_rejected(value):
    with pytest.raises(ContractError, match=KEY):
        validate_docker_host(value)


# unit: tools.container_runner.docker_cli.docker_env
def test_docker_env_with_host_does_not_inherit_endpoint(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "unix:///var/run/docker.sock")
    monkeypatch.setenv("DOCKER_CONTEXT", "desktop")
    env = docker_cli.docker_env(HOST)
    assert env["DOCKER_HOST"] == HOST and "DOCKER_CONTEXT" not in env


# unit: tools.container_runner.docker_cli.docker_env
def test_docker_env_without_host_is_unchanged(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "unix:///x.sock")
    monkeypatch.setenv("DOCKER_CONTEXT", "ctx")
    env = docker_cli.docker_env()
    assert (env["DOCKER_HOST"], env["DOCKER_CONTEXT"]) == ("unix:///x.sock", "ctx")


# verifies: F-001/AC-13
def test_cli_process_receives_the_endpoint(monkeypatch):
    monkeypatch.setattr(docker_cli, "find_docker", lambda: "/usr/bin/docker")
    monkeypatch.setenv("DOCKER_CONTEXT", "desktop")
    seen = {}

    def fake(cmd, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    docker_cli.docker_runner(HOST)(["ps"], runner=fake)
    assert seen["env"]["DOCKER_HOST"] == HOST and "DOCKER_CONTEXT" not in seen["env"]


def _spy_run_docker(monkeypatch, docker):
    hosts = []

    def spy(args, *, timeout=60, host=None, runner=None):
        hosts.append(host)
        return docker(args, timeout=timeout)

    monkeypatch.setattr(docker_cli, "run_docker", spy)
    return hosts


def _create_default(contract, capacity=None):
    return create_sandbox(contract, agent="default", subagent="s", task_id="t-1",
                          capacity=capacity or FakeCapacity(), uid=1000, gid=1000)


# verifies: F-001/AC-13
def test_create_sandbox_uses_the_contract_endpoint_for_every_call(monkeypatch):
    docker = FakeDocker()
    hosts = _spy_run_docker(monkeypatch, docker)
    sandbox = _create_default(dataclasses.replace(Contract(DIGEST, 1, "1g", 256, 600), docker_host=HOST))
    sandbox.exec(["true"], timeout=5)
    sandbox.destroy()
    assert len(hosts) >= 4 and set(hosts) == {HOST}


# verifies: F-001/FM-06
def test_unreachable_proxy_fails_the_task_and_rolls_back(monkeypatch):
    docker = FakeDocker(fail={"run": (1, "Cannot connect to the Docker daemon at unix:///nope/proxy.sock")})
    _spy_run_docker(monkeypatch, docker)
    capacity = FakeCapacity()
    with pytest.raises(SandboxError, match="docker run failed"):
        create_sandbox(Contract(DIGEST, 1, "1g", 256, 600, docker_host="unix:///nope/proxy.sock"),
                       agent="default", subagent="s", task_id="t-1", capacity=capacity, uid=1000, gid=1000)
    assert capacity.released == capacity.acquired and len(capacity.acquired) == 1


# verifies: F-001/FM-06
def test_missing_cli_fails_the_task(monkeypatch):
    monkeypatch.setattr(docker_cli, "find_docker", lambda: None)
    with pytest.raises(SandboxError, match="docker CLI not found"):
        _create_default(Contract(DIGEST, 1, "1g", 256, 600, docker_host="unix:///nope/proxy.sock"))


# verifies: F-001/AC-13
def test_reaper_loop_uses_the_injected_endpoint(monkeypatch):
    done = threading.Event()
    seen = []

    def fake_reap(agent, *, run, **_):
        seen.append(run)
        done.set()
        return []

    monkeypatch.setattr(reaper, "reap_orphans", fake_reap)
    runner = docker_cli.docker_runner(HOST)
    try:
        reaper.ensure_reaper_started("a", 3600, run=runner)
        assert done.wait(5)
    finally:
        reaper.stop_reaper()
    assert seen == [runner] and seen[0].keywords == {"host": HOST}


# verifies: F-001/FM-06
def test_symlink_to_the_daemon_socket_is_rejected(tmp_path):
    for target in ("/var/run/docker.sock", str(tmp_path / "docker.sock")):
        link = tmp_path / f"proxy-{len(target)}.sock"
        link.symlink_to(target)
        with pytest.raises(ContractError, match="daemon socket"):
            validate_docker_host(f"unix://{link}")


# verifies: F-001/AC-13
def test_endpoint_resolving_elsewhere_is_accepted(tmp_path):
    real = tmp_path / "real-proxy.sock"
    link = tmp_path / "proxy.sock"
    link.symlink_to(real)
    assert validate_docker_host(f"unix://{link}") == f"unix://{link}"


@pytest.mark.parametrize("host", [None, ""])
# verifies: F-001/FM-06
def test_docker_runner_without_an_endpoint_fails_closed(host):
    with pytest.raises(ContractError, match=KEY):
        docker_cli.docker_runner(host)


# verifies: F-001/FM-06
def test_create_sandbox_without_an_endpoint_fails_before_acquiring_anything(monkeypatch):
    called = []
    monkeypatch.setattr(docker_cli, "run_docker", lambda *a, **k: called.append(a))
    capacity = FakeCapacity()
    with pytest.raises(ContractError, match=KEY):
        _create_default(Contract(DIGEST, 1, "1g", 256, 600), capacity=capacity)
    assert called == [] and capacity.acquired == []


# verifies: F-001/FM-06
def test_reaper_and_sandbox_have_no_default_endpoint():
    # F-001: a caller that forgets ``run`` fails at once instead of inheriting DOCKER_HOST (ADR-005 decision 1).
    with pytest.raises(TypeError, match="run"):
        reaper.reap_orphans("a")
    with pytest.raises(TypeError, match="run"):
        reaper.ensure_reaper_started("a", 3600)
    with pytest.raises(TypeError, match="run"):
        Sandbox("c" * 64, "d" * 32, permit=None, capacity=FakeCapacity())
