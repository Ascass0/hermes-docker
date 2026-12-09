# F-001: create-body hardening of the socket proxy policy (AC-14; ADR-005 decision 3). No Docker.
import pytest

from tools.container_runner import docker_args as da
from tools.container_runner import labels as lb
from tools.container_runner.contract import Contract
from tools.container_runner.socket_proxy import policy
from tools.container_runner.socket_proxy.policy import (MAX_MEMORY_BYTES, MAX_NANO_CPUS, MAX_PIDS_LIMIT, Decision,
                                                        decide)
from tools.container_runner.socket_proxy.routes import owned_exec_id

from tests.fork.container_runner.test_socket_proxy_policy import EID, OWNER, _create, _host, _top

IMAGE = "img@sha256:" + "ab" * 32


@pytest.mark.parametrize("network", ["bridge", "", "default", "host", f"container:{'c' * 64}", "mcp-net", None,
                                     "None", "none "])
# verifies: F-001/AC-14
def test_create_network_must_be_exactly_none(network):
    decision = _create(_host(NetworkMode=network))
    assert decision == Decision(False, "network must be none")
    assert "mcp-net" not in decision.reason


@pytest.mark.parametrize("key,ceiling", [("PidsLimit", MAX_PIDS_LIMIT), ("Memory", MAX_MEMORY_BYTES),
                                         ("NanoCpus", MAX_NANO_CPUS)])
# verifies: F-001/AC-14
def test_resource_limits_are_allowed_up_to_the_ceiling(key, ceiling):
    assert _create(_host(**{key: ceiling})) == Decision(True, "create")


@pytest.mark.parametrize("key,ceiling", [("PidsLimit", MAX_PIDS_LIMIT), ("Memory", MAX_MEMORY_BYTES),
                                         ("NanoCpus", MAX_NANO_CPUS)])
# verifies: F-001/AC-14
def test_resource_limits_above_the_ceiling_are_denied(key, ceiling):
    for value in (ceiling + 1, 2**62):
        assert _create(_host(**{key: value})) == Decision(False, f"{key} exceeds the proxy ceiling")


# unit: tools.container_runner.socket_proxy (policy)
def test_ceilings_have_the_documented_values():
    assert (MAX_PIDS_LIMIT, MAX_MEMORY_BYTES, MAX_NANO_CPUS) == (4096, 64 * 1024**3, 64 * 10**9)


BAD_TMPFS = [
    f"rw,nosuid,exec,size=1m,{OWNER}", f"rw,suid,size=1m,{OWNER}", f"rw,nosuid,dev,size=1m,{OWNER}",
    "rw,nosuid,size=1m,uid=0,gid=1000", "rw,nosuid,size=1m,uid=1000,gid=0", f"rw,nosuid,{OWNER}",
    f"rw,nosuid,size=0,{OWNER}", f"rw,nosuid,size=2g,{OWNER}", f"rw,nosuid,size=1025m,{OWNER}",
    f"rw,nosuid,size=1073741825,{OWNER}", f"nosuid,rw,size=1m,{OWNER}", f"rw,nosuid,size=1M,{OWNER}",
    f"rw,nosuid,size=1m,{OWNER},mode=1777", f"rw,nosuid,size=1m,{OWNER},exec", "rw,nosuid,size=1m",
    f"rw,nosuid,size=-1m,{OWNER}", f"rw,nosuid,size=1m,uid=01000,gid=1000",
]


@pytest.mark.parametrize("options", BAD_TMPFS)
# verifies: F-001/AC-14
def test_create_tmpfs_options_must_match_the_runner_format(options):
    decision = _create(_host(Tmpfs={"/tmp": options, da.WORKDIR: f"rw,nosuid,size=1g,{OWNER}"}))
    assert not decision.allowed
    assert decision.reason.startswith("create body rejected: tmpfs")


@pytest.mark.parametrize("size", ["1g", "1024m", "1048576k", "1073741824", "1k"])
# verifies: F-001/AC-14
def test_create_tmpfs_size_is_allowed_up_to_one_gib(size):
    tmpfs = {"/tmp": f"rw,nosuid,size={size},{OWNER}", da.WORKDIR: f"rw,nosuid,size=1g,{OWNER}"}
    assert _create(_host(Tmpfs=tmpfs)) == Decision(True, "create")


# unit: tools.container_runner.docker_args.check_run_args
def test_runner_vector_keeps_passing_the_strict_tmpfs_check():
    args = da.build_run_args(Contract(IMAGE, 1, "1g", 256, 600), labels=lb.build_labels(
        agent="a", subagent="s", task_id="t", sandbox_id="b" * 32, engine="local", runtime="default"),
        sandbox_id="b" * 32, uid=1000, gid=1000)
    da.check_run_args(args)


@pytest.mark.parametrize("prefix", ["/v1.0", "/v1.3", "/v1.24", "/v1.39", "/v2.0", "/v2.54", "/v1.100", "/v9.99"])
# verifies: F-001/AC-14
def test_api_versions_outside_1_40_to_1_99_are_denied(prefix):
    decision = decide("GET", f"{prefix}/version", None, is_managed=lambda ref: True)
    assert decision == Decision(False, "API version is not supported")


@pytest.mark.parametrize("prefix", ["/v1.40", "/v1.54", "/v1.99", ""])
# verifies: F-001/AC-14
def test_api_versions_in_range_are_allowed(prefix):
    assert decide("GET", f"{prefix}/version", None, is_managed=lambda ref: True).allowed


@pytest.mark.parametrize("path,expected", [
    (f"/v1.54/exec/{EID}/start", EID), (f"/exec/{EID}/json", EID), (f"/v1.24/exec/{EID}/start", None),
    (f"/v1.54/exec/{EID}/resize", None), (f"/v1.54/containers/{EID}/json", None),
])
# unit: tools.container_runner.socket_proxy.routes.owned_exec_id
def test_owned_exec_id_follows_the_shared_route_schema(path, expected):
    assert owned_exec_id(path) == expected


# verifies: F-001/AC-14
def test_create_without_the_sandbox_id_label_is_denied_with_its_own_reason(monkeypatch):
    monkeypatch.setattr(policy, "check_run_args", lambda args: None)
    body = _top()
    del body["Labels"][lb.SANDBOX_ID]
    assert _create(body) == Decision(False, "the sandbox id label is missing")
