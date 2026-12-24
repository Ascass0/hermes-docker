# F-001: allow-list policy of the Docker socket proxy (AC-14; ADR-005 decisions 3 and 4). No Docker.
import copy
import json
from urllib.parse import quote

import pytest

from tools.container_runner import docker_args as da
from tools.container_runner import labels as lb
from tools.container_runner.socket_proxy.policy import MAX_BODY_BYTES, Decision, decide

SID = "b" * 32
NAME = f"{da.NAME_PREFIX}{SID}"
CID = "c" * 64
EID = "e" * 64
IMAGE = "img@sha256:" + "ab" * 32
OWNER = "uid=1000,gid=1000"
MANAGED_FILTERS = json.dumps({"label": {"container-runner.agent=default": True, f"{lb.MANAGED}=1": True}})


def _create_body() -> dict:
    """Body the Docker CLI 29.3.1 sends for the runner's own ``build_run_args`` vector (captured, API 1.54)."""
    labels = lb.build_labels(agent="default", subagent="r", task_id="t-1", sandbox_id=SID,
                             engine="local", runtime="default")
    host = {
        "Binds": None, "ContainerIDFile": "", "LogConfig": {"Type": "", "Config": {}}, "NetworkMode": "none",
        "PortBindings": {}, "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0}, "AutoRemove": False,
        "VolumeDriver": "", "VolumesFrom": None, "ConsoleSize": [0, 0], "CapAdd": None, "CapDrop": ["ALL"],
        "CgroupnsMode": "", "Dns": None, "DnsOptions": [], "DnsSearch": [], "ExtraHosts": None,
        "GroupAdd": None, "IpcMode": "", "Cgroup": "", "Links": None, "OomScoreAdj": 0, "PidMode": "",
        "Privileged": False, "PublishAllPorts": False, "ReadonlyRootfs": True,
        "SecurityOpt": ["no-new-privileges"],
        "Tmpfs": {"/tmp": f"rw,nosuid,size={da.TMP_SIZE},{OWNER}",
                  da.WORKDIR: f"rw,nosuid,size={da.WORK_SIZE},{OWNER}"},
        "UTSMode": "", "UsernsMode": "", "ShmSize": 0, "Isolation": "", "CpuShares": 0,
        "Memory": 1073741824, "NanoCpus": 1000000000, "CgroupParent": "", "BlkioWeight": 0,
        "BlkioWeightDevice": [], "BlkioDeviceReadBps": [], "BlkioDeviceWriteBps": [],
        "BlkioDeviceReadIOps": [], "BlkioDeviceWriteIOps": [], "CpuPeriod": 0, "CpuQuota": 0,
        "CpuRealtimePeriod": 0, "CpuRealtimeRuntime": 0, "CpusetCpus": "", "CpusetMems": "", "Devices": [],
        "DeviceCgroupRules": None, "DeviceRequests": None, "MemoryReservation": 0, "MemorySwap": 0,
        "MemorySwappiness": -1, "OomKillDisable": False, "PidsLimit": 256, "Ulimits": [], "CpuCount": 0,
        "CpuPercent": 0, "IOMaximumIOps": 0, "IOMaximumBandwidth": 0, "MaskedPaths": None,
        "ReadonlyPaths": None, "Init": True,
    }
    return {
        "Hostname": "", "Domainname": "", "User": "1000:1000", "AttachStdin": False, "AttachStdout": False,
        "AttachStderr": False, "Tty": False, "OpenStdin": False, "StdinOnce": False, "Env": None,
        "Cmd": list(da.WAIT_COMMAND), "Image": IMAGE, "Volumes": {}, "WorkingDir": da.WORKDIR,
        "Entrypoint": None, "Labels": labels, "HostConfig": host, "NetworkingConfig": {"EndpointsConfig": {}},
    }


def _exec_body() -> dict:
    return {"User": "", "Privileged": False, "Tty": False, "AttachStdin": True, "AttachStderr": True,
            "AttachStdout": True, "DetachKeys": "", "Env": None, "WorkingDir": da.WORKDIR,
            "Cmd": ["sh", "-c", "echo hi"]}


def _encode(body) -> bytes:
    return json.dumps(body).encode()


def _call(method, target, body=None, managed=True) -> Decision:
    seen = []

    def is_managed(ref):
        seen.append(ref)
        return managed

    return decide(method, target, body, is_managed=is_managed)


def _create(body=None, name=NAME, managed=True) -> Decision:
    raw = body if isinstance(body, bytes) else _encode(body if body is not None else _create_body())
    return _call("POST", f"/v1.54/containers/create?name={name}", raw, managed)


def _host(**over) -> dict:
    body = _create_body()
    body["HostConfig"].update(over)
    return body


def _top(**over) -> dict:
    body = _create_body()
    body.update(over)
    return body


ALLOWED = [
    ("HEAD", "/_ping", None),
    ("GET", "/version", None),
    ("GET", f"/images/{IMAGE}/json", None),
    ("GET", f"/images/ghcr.io/org/{IMAGE}/json", None),
    ("POST", f"/containers/{CID}/start", None),
    ("POST", f"/containers/{NAME}/start", b""),
    ("POST", f"/containers/{CID}/wait?condition=next-exit", None),
    ("GET", f"/containers/{CID}/json", None),
    ("GET", f"/containers/{NAME}/json", None),
    ("GET", f"/containers/json?all=1&filters={quote(MANAGED_FILTERS)}", None),
    ("POST", f"/containers/{NAME}/exec", _encode(_exec_body())),
    ("POST", f"/exec/{EID}/start", b'{"Detach":false,"Tty":false}'),
    ("GET", f"/exec/{EID}/json", None),
    ("DELETE", f"/containers/{NAME}?force=1", None),
]


@pytest.mark.parametrize("method,target,body", ALLOWED)
# verifies: F-001/AC-14
def test_inventory_operations_are_allowed(method, target, body):
    for prefix in ("", "/v1.54", "/v1.40", "/v1.99"):
        decision = _call(method, prefix + target, body)
        assert decision.allowed, decision.reason


# verifies: F-001/AC-14
def test_real_create_body_from_the_runner_vector_is_allowed():
    assert _create() == Decision(True, "create")
    assert _call("POST", f"/containers/create?name={NAME}", _encode(_create_body())).allowed


@pytest.mark.parametrize("method,target", [
    ("POST", f"/containers/{CID}/start"), ("GET", f"/containers/{CID}/json"),
    ("POST", f"/containers/{CID}/exec"), ("DELETE", f"/containers/{CID}?force=1"),
])
# verifies: F-001/AC-14
def test_unmanaged_container_operations_are_denied(method, target):
    body = _encode(_exec_body()) if target.endswith("/exec") else None
    decision = _call(method, target, body, managed=False)
    assert decision == Decision(False, "container is not managed")


# unit: tools.container_runner.socket_proxy (policy)
def test_is_managed_receives_the_container_reference():
    seen = []
    decide("DELETE", f"/v1.54/containers/{NAME}?force=1", None, is_managed=lambda ref: seen.append(ref) or True)
    assert seen == [NAME]


@pytest.mark.parametrize("method,target", [
    ("POST", "/images/create?fromImage=alpine&tag=latest"), ("POST", "/build"), ("POST", "/commit"),
    ("POST", "/volumes/create"), ("GET", "/volumes"), ("POST", "/networks/create"), ("GET", "/networks"),
    ("GET", "/plugins"), ("POST", "/swarm/init"), ("GET", "/secrets"), ("GET", "/info"), ("GET", "/events"),
    ("POST", f"/containers/{CID}/attach"), ("POST", f"/containers/{CID}/wait"),
    ("POST", f"/containers/{CID}/kill"), ("PUT", f"/containers/{CID}/archive?path=/"),
    ("GET", "/_ping"), ("POST", "/containers/prune"), ("GET", "/images/json"),
])
# verifies: F-001/AC-14
def test_operations_outside_the_inventory_are_denied(method, target):
    for prefix in ("", "/v1.54"):
        decision = _call(method, prefix + target)
        assert not decision.allowed


@pytest.mark.parametrize("method", ["get", "Get", "POST", "PUT", "PATCH"])
# verifies: F-001/AC-14
def test_method_must_match_exactly(method):
    assert not _call(method, "/version").allowed


@pytest.mark.parametrize("target", [
    "/v1.54/../containers/create", "/containers/x/../create", "//version", "/version/", "/v1.54//version",
    "/images/%2e%2e/json", "/images/a%2fb/json", "/./version", "/version#x", "/ver sion", "/version;x",
    "version", "", "/v1.54", "/v1.54/v1.54/version", "/V1.54/version", "/v1/version", "/v1.54x/version",
    "/version\x00", "/containers/с" + "c" * 63 + "/json",
])
# verifies: F-001/AC-14
def test_noisy_paths_are_denied(target):
    assert not _call("GET", target).allowed


@pytest.mark.parametrize("method,target", [
    ("GET", "/version?x=1"), ("GET", "/version?a"), ("GET", "/version?x=1&x=2"), ("GET", "/version?%ZZ"),
    ("GET", "/version?a=b?c"), ("DELETE", f"/containers/{CID}?force=1&v=1"),
    ("DELETE", f"/containers/{CID}?force=0"), ("DELETE", f"/containers/{CID}"),
    ("DELETE", f"/containers/{CID}?force=1&force=1"), ("POST", f"/containers/{CID}/start?detachKeys=x"),
])
# verifies: F-001/AC-14
def test_unexpected_query_parameters_are_denied(method, target):
    assert not _call(method, target).allowed


@pytest.mark.parametrize("target", ["/version", f"/containers/{CID}/json", f"/containers/{CID}/start"])
# verifies: F-001/AC-14
def test_body_on_bodiless_operations_is_denied(target):
    method = "POST" if target.endswith("/start") else "GET"
    assert _call(method, target, b"{}") == Decision(False, "request body is not allowed")


@pytest.mark.parametrize("ref", ["c" * 63, "c" * 65, "C" * 64, "container-runner-" + "b" * 31, "other", "json2"])
# verifies: F-001/AC-14
def test_container_reference_must_be_an_id_or_runner_name(ref):
    assert not _call("GET", f"/containers/{ref}/json").allowed


@pytest.mark.parametrize("eid", ["e" * 63, NAME, "E" * 64])
# verifies: F-001/AC-14
def test_exec_id_must_be_64_hex(eid):
    assert not _call("GET", f"/exec/{eid}/json").allowed


@pytest.mark.parametrize("ref", ["alpine:latest", "alpine", "img@sha256:" + "a" * 63])
# verifies: F-001/AC-14
def test_image_inspect_needs_a_digest(ref):
    assert _call("GET", f"/images/{ref}/json") == Decision(False, "image must be pinned by digest")


@pytest.mark.parametrize("over,reason", [
    ({"Privileged": True}, "privileged containers are not allowed"),
    ({"Binds": ["/:/host"]}, "bind mounts are not allowed"),
    ({"Binds": ["/var/run/docker.sock:/var/run/docker.sock"]}, "bind mounts are not allowed"),
    ({"Mounts": [{"Type": "bind", "Source": "/", "Target": "/h"}]}, "mounts are not allowed"),
    ({"VolumesFrom": ["other"]}, "volumes from other containers are not allowed"),
    ({"PidMode": "host"}, "host or shared namespaces are not allowed"),
    ({"IpcMode": "host"}, "host or shared namespaces are not allowed"),
    ({"UsernsMode": "host"}, "host or shared namespaces are not allowed"),
    ({"UTSMode": "host"}, "host or shared namespaces are not allowed"),
    ({"CgroupnsMode": "host"}, "host or shared namespaces are not allowed"),
    ({"PidMode": f"container:{CID}"}, "host or shared namespaces are not allowed"),
    ({"Devices": [{"PathOnHost": "/dev/sda"}]}, "devices are not allowed"),
    ({"CapAdd": ["SYS_ADMIN"]}, "added capabilities are not allowed"),
    ({"MaskedPaths": []}, "masked paths must keep the default"),
    ({"ReadonlyPaths": []}, "read-only paths must keep the default"),
    ({"Privileged": 1}, "privileged containers are not allowed"),
])
# verifies: F-001/AC-14
def test_create_rejects_host_escapes(over, reason):
    assert _create(_host(**over)) == Decision(False, reason)


@pytest.mark.parametrize("over", [
    {"NetworkMode": "host"}, {"NetworkMode": f"container:{CID}"}, {"CapDrop": []}, {"CapDrop": ["NET_RAW"]},
    {"CapDrop": ["ALL", "ALL"]}, {"CapDrop": None}, {"SecurityOpt": []},
    {"SecurityOpt": ["no-new-privileges", "seccomp=unconfined"]}, {"SecurityOpt": ["apparmor=unconfined"]},
    {"ReadonlyRootfs": False}, {"ReadonlyRootfs": None}, {"Init": False}, {"PidsLimit": 0},
    {"PidsLimit": -1}, {"Memory": 0}, {"NanoCpus": 0}, {"Tmpfs": {"/tmp": "size=1m,uid=1,gid=1"}},
    {"Tmpfs": {"/tmp:exec": f"size=1m,{OWNER}", da.WORKDIR: f"size=1m,{OWNER}"}},
    {"Tmpfs": {"/tmp": "rw", da.WORKDIR: f"size=1m,{OWNER}"}},
])
# verifies: F-001/AC-14
def test_create_reuses_the_run_vector_rules(over):
    decision = _create(_host(**over))
    assert not decision.allowed


@pytest.mark.parametrize("user", ["", "0:0", "0:1000", "1000:0", "root", "1000", None, 1000, "1000:1000\n"])
# verifies: F-001/AC-14
def test_create_rejects_root_or_missing_user(user):
    assert not _create(_top(User=user)).allowed


@pytest.mark.parametrize("image", ["alpine:latest", "img@sha256:" + "a" * 63, "-x@sha256:" + "ab" * 32, None])
# verifies: F-001/AC-14
def test_create_rejects_images_not_pinned_by_digest(image):
    decision = _create(_top(Image=image))
    assert not decision.allowed and "x@sha256" not in decision.reason


# verifies: F-001/AC-14
def test_create_rejects_wrong_labels():
    missing = _create_body()
    del missing["Labels"][lb.TASK_ID]
    unmanaged = _create_body()
    unmanaged["Labels"][lb.MANAGED] = "0"
    extra = _create_body()
    extra["Labels"]["container-runner.extra"] = "x"
    other = _create_body()
    other["Labels"][lb.SANDBOX_ID] = "d" * 32
    for body in (missing, unmanaged, extra, other, _top(Labels=None)):
        assert not _create(body).allowed


@pytest.mark.parametrize("over,reason", [
    ({"Env": ["SECRET=x"]}, "environment variables are not allowed"),
    ({"Volumes": {"/data": {}}}, "anonymous volumes are not allowed"),
    ({"Entrypoint": ["sh"]}, "entrypoint override is not allowed"),
    ({"Entrypoint": []}, "entrypoint override is not allowed"),
    ({"NetworkingConfig": {"EndpointsConfig": {"host": {}}}}, "network endpoints are not allowed"),
    ({"Tty": True}, "top-level.Tty must keep its default"),
])
# verifies: F-001/AC-14
def test_create_rejects_top_level_overrides(over, reason):
    assert _create(_top(**over)) == Decision(False, reason)


@pytest.mark.parametrize("over", [{"Cmd": ["sh"]}, {"WorkingDir": "/"}, {"HostConfig": None}])
# verifies: F-001/AC-14
def test_create_rejects_command_workdir_or_missing_host_config(over):
    assert not _create(_top(**over)).allowed


@pytest.mark.parametrize("where,key", [
    ("top", "ExposedPorts"), ("top", "hostconfig"), ("host", "Sysctls"), ("host", "privileged"),
    ("host", "Runtime"), ("host", "CapAdd ")])
# verifies: F-001/AC-14
def test_create_rejects_unknown_keys_without_echoing_them(where, key):
    body = _create_body()
    (body if where == "top" else body["HostConfig"])[key] = {"net.ipv4.ip_forward": "1"}
    decision = _create(body)
    assert not decision.allowed and key not in decision.reason and "ip_forward" not in decision.reason


@pytest.mark.parametrize("key", ["PortBindings", "GroupAdd", "CgroupParent", "Ulimits", "LogConfig",
                                 "RestartPolicy", "OomScoreAdj", "DeviceRequests", "ShmSize"])
# verifies: F-001/AC-14
def test_create_rejects_non_default_host_settings(key):
    value = {"PortBindings": {"80/tcp": [{"HostPort": "80"}]}, "GroupAdd": ["0"], "CgroupParent": "/",
             "Ulimits": [{"Name": "nproc", "Soft": 1, "Hard": 1}], "LogConfig": {"Type": "syslog", "Config": {}},
             "RestartPolicy": {"Name": "always", "MaximumRetryCount": 0}, "OomScoreAdj": -1000,
             "DeviceRequests": [{"Count": -1}], "ShmSize": 1}[key]
    assert _create(_host(**{key: value})) == Decision(False, f"HostConfig.{key} must keep its default")


@pytest.mark.parametrize("name", ["", "other", f"{NAME}x", f"{da.NAME_PREFIX}{'d' * 32}", f"{NAME}%0A"])
# verifies: F-001/AC-14
def test_create_name_must_be_the_sandbox_name(name):
    assert not _create(name=name).allowed


@pytest.mark.parametrize("target", ["/containers/create", f"/containers/create?name={NAME}&platform=x"])
# verifies: F-001/AC-14
def test_create_query_must_be_only_the_name(target):
    assert not _call("POST", target, _encode(_create_body())).allowed


@pytest.mark.parametrize("raw", [b"", b"not json", b"[]", b"\xff\xfe", b'{"Image": NaN}',
                                 b'{"User": "1000:1000", "User": "0:0"}'])
# verifies: F-001/AC-14
def test_create_rejects_unparseable_bodies(raw):
    assert not _create(raw).allowed


# verifies: F-001/AC-14
def test_bodies_over_the_size_limit_are_denied():
    body = _create_body()
    body["Hostname"] = "x" * MAX_BODY_BYTES
    assert _create(body) == Decision(False, "request body is too large")


@pytest.mark.parametrize("over", [{"Privileged": True}, {"User": "0"}, {"Env": ["A=1"]}, {"Cmd": []},
                                  {"Cmd": "sh"}, {"Cmd": ["sh", 1]}, {"Tty": "yes"}, {"Unknown": 1},
                                  {"Privileged": 0}])
# verifies: F-001/AC-14
def test_exec_create_rejects_unsafe_bodies(over):
    body = _exec_body()
    body.update(over)
    assert not _call("POST", f"/containers/{NAME}/exec", _encode(body)).allowed


# verifies: F-001/AC-14
def test_exec_create_allows_multiline_commands_but_not_nul():
    # Found by the real-Docker evals: the terminal backend sends "exec 2>&1\n<command>" to bash -c.
    body = _exec_body()
    body["Cmd"] = ["bash", "-c", "exec 2>&1\npwd\techo hi"]
    assert _call("POST", f"/containers/{NAME}/exec", _encode(body)).allowed
    body["Cmd"] = ["bash", "-c", "echo\u0000hi"]
    assert not _call("POST", f"/containers/{NAME}/exec", _encode(body)).allowed


# verifies: F-001/AC-14
def test_exec_create_needs_cmd_and_json():
    body = _exec_body()
    del body["Cmd"]
    for raw in (_encode(body), b"", b"nope"):
        assert not _call("POST", f"/containers/{NAME}/exec", raw).allowed


@pytest.mark.parametrize("raw", [b"", b"[]", b'{"Detach": 1}', b'{"Privileged": true}'])
# verifies: F-001/AC-14
def test_exec_start_rejects_unknown_bodies(raw):
    assert not _call("POST", f"/exec/{EID}/start", raw).allowed


@pytest.mark.parametrize("filters", [
    None, "", "{}", "not json", json.dumps({"label": {"container-runner.agent=default": True}}),
    json.dumps({"label": [f"{lb.MANAGED}=1"]}),
    json.dumps({"label": {f"{lb.MANAGED}=1": True}, "status": {"running": True}}),
    json.dumps({"label": {f"{lb.MANAGED}=1": False}}), json.dumps([f"{lb.MANAGED}=1"]),
])
# verifies: F-001/AC-14
def test_container_list_requires_the_managed_label_filter(filters):
    target = "/containers/json?all=1" + ("" if filters is None else f"&filters={quote(filters)}")
    assert not _call("GET", target).allowed


# verifies: F-001/AC-14
def test_container_list_rejects_extra_parameters():
    assert not _call("GET", f"/containers/json?all=1&size=1&filters={quote(MANAGED_FILTERS)}").allowed
    assert not _call("GET", f"/containers/json?all=2&filters={quote(MANAGED_FILTERS)}").allowed


# unit: tools.container_runner.socket_proxy (policy)
def test_decision_is_immutable_and_body_is_not_mutated():
    body = _create_body()
    snapshot = copy.deepcopy(body)
    decision = _create(body)
    with pytest.raises(AttributeError):
        decision.allowed = False  # type: ignore[misc]
    assert body == snapshot
