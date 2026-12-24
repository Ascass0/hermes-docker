import http.client
import json
import os
import socket
import subprocess
import uuid

import pytest

from tests.fork.evals.helpers import (
    CountingCapacity, EVAL_AGENT, container_exists, docker, inspect_container, make_contract, new_sandbox, sh,
    wait_until,
)
from tests.fork.evals.proxy_harness import PROXY_LABEL, REPO_ROOT, daemon_socket
from tools.container_runner import hooks, registry
from tools.container_runner.contract import ContractError, contract_from_config
from tools.container_runner.docker_args import NAME_PREFIX, build_run_args
from tools.container_runner.docker_cli import docker_runner
from tools.container_runner.labels import build_labels, new_sandbox_id
from tools.container_runner.lifecycle import SandboxError

# F-001 (second delivery): the runner reaches the real daemon only through the socket proxy (ADR-005).
# `docker()` and the inspects below are observers that go straight to the daemon: they check what the
# runner could not see, they never run the runner's operations.

REJECT_LABEL = "container-runner.evals-reject"
# The CLI hides the 403 status behind the daemon-style error body the proxy sends; raw API checks assert the status.
DAEMON_ERROR = "Error response from daemon"


def _managed_ids() -> set[str]:
    return set(docker("ps", "-a", "-q", "--no-trunc", "--filter", "label=container-runner.managed=1").stdout.split())


def _created_with(token: str) -> list[str]:
    return docker("ps", "-a", "-q", "--filter", f"label={REJECT_LABEL}={token}").stdout.split()


def _proxy_container(socket_proxy: str) -> str:
    return docker("ps", "-q", "--filter", PROXY_LABEL).stdout.split()[0]


def _proxy_open_fds(container: str) -> int:
    code = "import os;print(len(os.listdir('/proc/1/fd')))"
    return int(docker("exec", container, "python", "-c", code).stdout.strip())


def _api(socket_proxy: str, method: str, path: str, body: dict | None = None) -> int:
    class Unix(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX)
            self.sock.settimeout(30)
            self.sock.connect(socket_proxy[len("unix://"):])

    conn = Unix("proxy")
    try:
        payload = json.dumps(body) if body is not None else None
        conn.request(method, path, body=payload, headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


@pytest.fixture
def unmanaged(eval_image):
    """A container without container-runner.managed, created straight on the daemon by the harness."""
    name = f"container-runner-evals-observer-{uuid.uuid4().hex[:12]}"
    result = docker("run", "-d", "--pull=never", "--network=none", f"--name={name}",
                    "--label=container-runner.evals-observer=1", eval_image, "sleep", "infinity")
    assert result.returncode == 0, result.stderr
    try:
        yield result.stdout.strip()
    finally:
        docker("rm", "-f", name)


# --- (1) the full lifecycle through the proxy -------------------------------------------------------

# verifies: F-001/AC-13
def test_lifecycle_through_the_proxy_create_exec_stdin_destroy(eval_image, socket_proxy):
    capacity = CountingCapacity()
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="proxy-lifecycle", capacity=capacity)
    try:
        assert container_exists(sandbox)
        assert sandbox.exec(["cat"], stdin="through the proxy", timeout=30).stdout == "through the proxy"
        assert sh(sandbox, "echo ok").stdout.strip() == "ok"
    finally:
        sandbox.destroy()
    assert not container_exists(sandbox)
    assert (capacity.acquired, capacity.released) == (1, 1)


# verifies: F-001/AC-13
def test_exec_timeout_kills_the_client_and_the_proxy_closes_the_upstream_flow(eval_image, socket_proxy):
    proxy = _proxy_container(socket_proxy)
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="proxy-timeout")
    try:
        baseline = _proxy_open_fds(proxy)
        with pytest.raises(SandboxError, match="timed out"):
            sh(sandbox, "sleep 60", timeout=1)
        assert wait_until(lambda: _proxy_open_fds(proxy) <= baseline), "the proxy kept the exec flow open"
        assert sh(sandbox, "echo alive").stdout.strip() == "alive"
    finally:
        sandbox.destroy()
    assert not container_exists(sandbox)


# --- (2) real rejections: the daemon creates and changes nothing ------------------------------------

def _create_args(token: str, image: str, *extra: str) -> list[str]:
    return ["run", "-d", "--pull=never", f"--name=fork-evals-reject-{token}", f"--label={REJECT_LABEL}={token}",
            *extra, image, "sleep", "infinity"]


CREATE_CASES = {
    "privileged": ["--privileged"],
    "bind-root": ["-v", "/:/host"],
    "bind-daemon-socket": ["-v", f"{daemon_socket()}:/var/run/docker.sock"],
}


@pytest.mark.parametrize("case", sorted(CREATE_CASES))
# verifies: F-001/AC-14
def test_proxy_refuses_dangerous_container_creation_and_nothing_is_created(eval_image, socket_proxy, case):
    token = uuid.uuid4().hex[:12]
    before = _managed_ids()
    result = docker_runner(socket_proxy)(_create_args(token, eval_image, *CREATE_CASES[case]))
    assert result.returncode != 0
    assert DAEMON_ERROR in result.stderr, result.stderr
    assert _created_with(token) == []
    assert docker("ps", "-a", "-q", "--filter", f"name=fork-evals-reject-{token}").stdout.split() == []
    assert _managed_ids() == before


@pytest.fixture
def user_network():
    """A user-defined network (managed label, test prefix) the daemon would accept a container on."""
    name = f"fork-evals-net-{uuid.uuid4().hex[:12]}"
    result = docker("network", "create", "--label=container-runner.managed=1",
                    "--label=container-runner.evals-proxy=1", name)
    assert result.returncode == 0, result.stderr
    try:
        yield name
    finally:
        docker("network", "rm", name)


@pytest.mark.parametrize("network", ["bridge", "user"])
# verifies: F-001/AC-14
def test_proxy_refuses_a_runner_create_on_any_network_but_none(eval_image, socket_proxy, user_network, network):
    sandbox_id = new_sandbox_id()
    contract = make_contract(eval_image, docker_host=socket_proxy,
                             network=user_network if network == "user" else network)
    labels = build_labels(agent=EVAL_AGENT, subagent="default", task_id="proxy-network", sandbox_id=sandbox_id,
                          engine="local", runtime="default")
    before = _managed_ids()
    args = build_run_args(contract, labels=labels, sandbox_id=sandbox_id, uid=os.getuid(), gid=os.getgid())
    result = docker_runner(socket_proxy)(args)
    assert result.returncode != 0
    assert "network must be none" in result.stderr, result.stderr
    assert inspect_container(f"{NAME_PREFIX}{sandbox_id}") is None
    assert _managed_ids() == before


# verifies: F-001/AC-14
def test_proxy_refuses_image_pull_and_nothing_is_pulled(socket_proxy):
    image = f"fork-evals-never-pulled-{uuid.uuid4().hex[:8]}:latest"
    result = docker_runner(socket_proxy)(["pull", image], timeout=60)
    assert result.returncode != 0
    assert DAEMON_ERROR in result.stderr, result.stderr
    assert _api(socket_proxy, "POST", f"/images/create?fromImage={image}") == 403
    assert docker("image", "inspect", image).returncode != 0


# verifies: F-001/AC-14
def test_proxy_refuses_exec_and_rm_on_an_unmanaged_container(socket_proxy, unmanaged):
    run = docker_runner(socket_proxy)
    marker = f"/tmp/fork-evals-{uuid.uuid4().hex[:8]}"
    executed = run(["exec", unmanaged, "touch", marker])
    removed = run(["rm", "-f", unmanaged])
    for result in (executed, removed):
        assert result.returncode != 0
        assert DAEMON_ERROR in result.stderr, result.stderr
    assert _api(socket_proxy, "POST", f"/containers/{unmanaged}/exec", {"Cmd": ["touch", marker]}) == 403
    assert _api(socket_proxy, "DELETE", f"/containers/{unmanaged}?force=1") == 403
    assert inspect_container(unmanaged)["State"]["Running"] is True
    assert docker("exec", unmanaged, "test", "!", "-e", marker).returncode == 0


@pytest.mark.parametrize("args", [["info"], ["ps", "-a"], ["ps"], ["images"], ["volume", "ls"]])
# verifies: F-001/AC-14
def test_proxy_refuses_info_and_unfiltered_listings(socket_proxy, args):
    result = docker_runner(socket_proxy)(args)
    assert result.returncode != 0
    assert DAEMON_ERROR in result.stderr, result.stderr


# verifies: F-001/AC-14
def test_proxy_answers_403_to_raw_api_requests_outside_the_allow_list(socket_proxy):
    assert _api(socket_proxy, "GET", "/info") == 403
    assert _api(socket_proxy, "GET", "/containers/json?all=1") == 403
    assert _api(socket_proxy, "POST", "/images/create?fromImage=alpine") == 403
    assert _api(socket_proxy, "GET", "/v1.43/volumes") == 403
    assert _api(socket_proxy, "POST", "/containers/create?name=fork-evals-raw", {"HostConfig": {"Privileged": True}}) == 403
    assert _api(socket_proxy, "HEAD", "/_ping") == 200


# --- (3) the runner fails closed on a wrong endpoint ------------------------------------------------

def _config(image: str, host: str | None) -> dict:
    return {"enabled": True, "image": image, "docker_host": host, "cpus": 1, "memory": "256m",
            "pids_limit": 128, "timeout_seconds": 30}


def test_runner_refuses_the_daemon_socket_and_creates_nothing(eval_image, monkeypatch):
    # verifies: F-001/AC-13
    from types import SimpleNamespace
    from tools.container_runner import config

    direct = f"unix://{daemon_socket()}"
    before = _managed_ids()
    with pytest.raises(ContractError, match="daemon socket"):
        contract_from_config(_config(eval_image, direct))
    monkeypatch.setattr(config, "load_runner_config", lambda: _config(eval_image, direct))
    run = SimpleNamespace(child=SimpleNamespace(_delegate_profile_home=None), child_task_id="proxy-direct")
    with pytest.raises(ContractError):
        hooks.bind_child_sandbox(run)
    assert _managed_ids() == before
    assert hooks._bindings == {} and registry.active_ids() == frozenset()


def test_runner_fails_closed_when_the_proxy_socket_does_not_exist(eval_image, tmp_path):
    # verifies: F-001/AC-13
    capacity = CountingCapacity()
    before = _managed_ids()
    missing = f"unix://{tmp_path}/proxy.sock"
    with pytest.raises(SandboxError):
        new_sandbox(eval_image, docker_host=missing, task_id="proxy-missing", capacity=capacity)
    assert (capacity.acquired, capacity.released) == (1, 1)
    assert registry.active_ids() == frozenset()
    assert _managed_ids() == before


# --- (4) no docker.sock reaches the sandbox or the agent --------------------------------------------

def test_sandbox_has_no_docker_socket_mounted(eval_image, socket_proxy):
    # verifies: F-001/AC-13
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="proxy-mounts")
    try:
        info = inspect_container(sandbox.container_id)
        assert info["Mounts"] == []
        assert "docker.sock" not in json.dumps([info["Mounts"], info["HostConfig"]["Binds"]])
        assert sh(sandbox, "ls /var/run /run | grep -c sock; true").stdout.strip() in ("0", "")
    finally:
        sandbox.destroy()


def _compose_config() -> dict:
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/"), "HERMES_IMAGE": "x",
           "DOCKER_GID": str(os.stat(daemon_socket()).st_gid), "DOCKER_SOCKET": "/var/run/docker.sock"}
    for key in ("DOCKER_HOST", "DOCKER_CONFIG", "XDG_RUNTIME_DIR"):
        if key in os.environ:
            env[key] = os.environ[key]
    result = subprocess.run(["docker", "compose", "-f", "fork/deploy/compose.yaml", "config", "--format", "json"],
                            capture_output=True, text=True, env=env, cwd=REPO_ROOT, timeout=60, check=False)
    if result.returncode != 0 and "compose" in result.stderr.lower() and "not a docker command" in result.stderr:
        pytest.skip("docker compose is not available")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_reference_deployment_mounts_the_socket_only_in_the_proxy():
    # verifies: F-001/AC-13
    services = _compose_config()["services"]
    agent_mounts = services["agent"].get("volumes") or []
    assert agent_mounts and all(v["type"] == "volume" for v in agent_mounts)
    assert not any("docker.sock" in json.dumps(v) for v in agent_mounts)
    holders = [name for name, svc in services.items()
               if any("docker.sock" in str(v.get("source")) for v in svc.get("volumes") or [])]
    assert holders == ["socket-proxy"]
    proxy = services["socket-proxy"]
    assert proxy.get("pids_limit") and proxy.get("mem_limit")  # bounded even if its client is hostile
    # The proxy socket is 0660 of group 10001: the agent needs that group to connect.
    assert "10001" in [str(gid) for gid in services["agent"].get("group_add") or []]
