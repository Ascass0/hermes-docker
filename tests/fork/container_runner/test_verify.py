# F-001: verification of the real container against the contract (no Docker).
import copy

import pytest

from tools.container_runner import Contract
from tools.container_runner import labels as lb
from tools.container_runner.verify import VerificationError, memory_bytes, nano_cpus, verify_container

DIGEST = "img@sha256:" + "cd" * 32
SID = "c" * 32
UID = GID = 1000
CONTRACT = Contract(DIGEST, 1, "1g", 256, 600)
LABELS = lb.build_labels(agent="default", subagent="researcher", task_id="t-1", sandbox_id=SID,
                         engine="local", runtime="default")
TMPFS_OPTS = "rw,nosuid,size=256m,uid=1000,gid=1000"
IMAGE_ENV = ["PATH=/usr/local/bin:/usr/bin:/bin", "LANG=C.UTF-8"]


def good_inspect():
    return {
        "Name": f"/container-runner-{SID}",
        "Config": {"Image": DIGEST, "Labels": dict(LABELS), "User": "1000:1000",
                   "Env": list(IMAGE_ENV)},
        "HostConfig": {
            "CapDrop": ["ALL"], "CapAdd": None, "SecurityOpt": ["no-new-privileges"],
            "ReadonlyRootfs": True, "NetworkMode": "none", "PidsLimit": 256,
            "Memory": 1024 ** 3, "NanoCpus": 1_000_000_000, "Init": True, "Privileged": False,
            "Binds": None, "Devices": [], "Mounts": None, "Runtime": "runc",
            "Tmpfs": {"/tmp": TMPFS_OPTS, "/work": TMPFS_OPTS},
            "PidMode": "", "IpcMode": "private", "UTSMode": "", "UsernsMode": "",
        },
        "Mounts": [],
    }


def _verify(inspect, contract=CONTRACT, image_env=IMAGE_ENV):
    verify_container(inspect, contract=contract, labels=LABELS, sandbox_id=SID, uid=UID, gid=GID,
                     image_env=image_env)


def _set(path, value):
    def mutate(doc):
        *parents, leaf = path.split(".")
        target = doc
        for key in parents:
            target = target[key]
        target[leaf] = value
    return mutate


def _extra_label(doc):
    doc["Config"]["Labels"]["container-runner.extra"] = "x"


def _wrong_managed_label(doc):
    doc["Config"]["Labels"][lb.MANAGED] = "0"


def _missing_label(doc):
    del doc["Config"]["Labels"][lb.SANDBOX_ID]


def _secret_env(name):
    def mutate(doc):
        doc["Config"]["Env"].append(f"{name}=not-a-real-secret")
    return mutate


# One mutation per verified requirement; shared with test_lifecycle for AC-08.
REQUIREMENT_VIOLATIONS = {
    "name": _set("Name", "/other"),
    "image_by_tag": _set("Config.Image", "img:latest"),
    "image_other_digest": _set("Config.Image", "img@sha256:" + "ef" * 32),
    "extra_label": _extra_label,
    "missing_label": _missing_label,
    "wrong_label_value": _wrong_managed_label,
    "user_root": _set("Config.User", "0:0"),
    "user_other": _set("Config.User", "1001:1000"),
    "cap_drop": _set("HostConfig.CapDrop", []),
    "cap_add": _set("HostConfig.CapAdd", ["NET_ADMIN"]),
    "no_new_privileges_missing": _set("HostConfig.SecurityOpt", []),
    "security_opt_extra": _set("HostConfig.SecurityOpt", ["no-new-privileges", "seccomp=unconfined"]),
    "rootfs_writable": _set("HostConfig.ReadonlyRootfs", False),
    "network": _set("HostConfig.NetworkMode", "bridge"),
    "pids_limit": _set("HostConfig.PidsLimit", 0),
    "memory": _set("HostConfig.Memory", 0),
    "nano_cpus": _set("HostConfig.NanoCpus", 0),
    "init": _set("HostConfig.Init", False),
    "privileged": _set("HostConfig.Privileged", True),
    "pid_host": _set("HostConfig.PidMode", "host"),
    "ipc_container": _set("HostConfig.IpcMode", "container:abc"),
    "binds": _set("HostConfig.Binds", ["/srv/data:/data:ro"]),
    "devices": _set("HostConfig.Devices", [{"PathOnHost": "/dev/fuse"}]),
    "host_mounts": _set("HostConfig.Mounts", [{"Type": "volume", "Target": "/data"}]),
    "anonymous_volume": _set("Mounts", [{"Type": "volume", "Destination": "/data"}]),
    "docker_socket": _set("Mounts", [{"Type": "bind", "Source": "/var/run/docker.sock",
                                      "Destination": "/var/run/docker.sock"}]),
    "tmpfs_missing": _set("HostConfig.Tmpfs", {"/tmp": TMPFS_OPTS}),
    "tmpfs_unbounded": _set("HostConfig.Tmpfs", {"/tmp": "rw", "/work": TMPFS_OPTS}),
    "env_api_key": _secret_env("OPENAI_API_KEY"),
    "env_token": _secret_env("gh_token"),
    "env_secret": _secret_env("MY_SECRET"),
    "env_password": _secret_env("DB_Password"),
    "env_credential": _secret_env("CREDENTIALS_FILE"),
}


def test_good_container_passes():
    # verifies: F-001/AC-02
    _verify(good_inspect())


@pytest.mark.parametrize("name", sorted(REQUIREMENT_VIOLATIONS))
def test_each_requirement_violation_fails_closed(name):
    # verifies: F-001/AC-08
    doc = good_inspect()
    REQUIREMENT_VIOLATIONS[name](doc)
    with pytest.raises(VerificationError) as err:
        _verify(doc)
    assert len(err.value.problems) >= 1


def test_all_discrepancies_are_listed():
    # verifies: F-001/AC-08
    doc = good_inspect()
    for name in ("cap_add", "network", "init", "env_token"):
        REQUIREMENT_VIOLATIONS[name](doc)
    with pytest.raises(VerificationError) as err:
        _verify(doc)
    assert len(err.value.problems) == 4


def test_missing_sections_fail_closed():
    # verifies: F-001/AC-08
    with pytest.raises(VerificationError):
        _verify({})


def test_labels_and_variables_of_the_image_itself_are_allowed():
    # verifies: F-001/AC-02
    doc = good_inspect()
    doc["Config"]["Labels"]["org.opencontainers.image.source"] = "https://example.invalid/repo"
    doc["Config"]["Env"].append("GPG_KEY=declared-by-the-image")
    _verify(doc, image_env=[*IMAGE_ENV, "GPG_KEY=declared-by-the-image"])


# unit: tools.container_runner (verify)
def test_contract_network_is_honoured():
    doc = good_inspect()
    doc["HostConfig"]["NetworkMode"] = "sandbox-net"
    _verify(doc, Contract(DIGEST, 1, "1g", 256, 600, network="sandbox-net"))


# unit: tools.container_runner (verify)
def test_runtime_checked_only_when_not_default():
    doc = good_inspect()
    contract = Contract(DIGEST, 1, "1g", 256, 600, runtime="runsc")
    with pytest.raises(VerificationError):
        _verify(copy.deepcopy(doc), contract)
    doc["HostConfig"]["Runtime"] = "runsc"
    labels = {**LABELS, lb.RUNTIME: "runsc"}
    verify_container(doc | {"Config": {**doc["Config"], "Labels": labels}}, contract=contract,
                     labels=labels, sandbox_id=SID, uid=UID, gid=GID,
                     image_env=IMAGE_ENV)


# unit: tools.container_runner (verify)
def test_unparseable_contract_limits_fail_closed():
    with pytest.raises(VerificationError):
        _verify(good_inspect(), Contract(DIGEST, "lots", "huge", 256, 600))


# unit: tools.container_runner (verify)
@pytest.mark.parametrize("value,expected", [("1g", 1024 ** 3), ("512m", 512 * 1024 ** 2),
                                            ("1.5G", int(1.5 * 1024 ** 3)), ("2gb", 2 * 1024 ** 3),
                                            ("100", 100)])
# unit: tools.container_runner (verify)
def test_memory_units(value, expected):
    assert memory_bytes(value) == expected


# unit: tools.container_runner (verify)
def test_nano_cpus():
    assert nano_cpus(1) == 1_000_000_000 and nano_cpus("0.5") == 500_000_000
