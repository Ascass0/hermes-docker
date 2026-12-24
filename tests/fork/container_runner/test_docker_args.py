# F-001: docker run vector construction and validation (no Docker).
import pytest

from tools.container_runner import Contract
from tools.container_runner import docker_args as da
from tools.container_runner import labels as lb

DIGEST = "img@sha256:" + "ab" * 32
SID = "b" * 32


def _args(contract=None, **over):
    contract = contract or Contract(DIGEST, 1, "1g", 256, 600)
    kw = dict(agent="default", subagent="researcher", task_id="t-1", sandbox_id=SID, uid=1000, gid=1000)
    kw.update(over)
    labels = lb.build_labels(agent=kw["agent"], subagent=kw["subagent"], task_id=kw["task_id"],
                             sandbox_id=kw["sandbox_id"], engine=contract.engine, runtime=contract.runtime)
    return da.build_run_args(contract, labels=labels, sandbox_id=kw["sandbox_id"], uid=kw["uid"], gid=kw["gid"])


def test_hardening_and_image():
    # verifies: F-001/AC-02
    args = _args()
    assert args[0] == "run" and "--init" in args and "--read-only" in args
    assert "--cap-drop=ALL" in args and "--security-opt=no-new-privileges" in args
    assert "--pids-limit=256" in args and "--cpus=1" in args and "--memory=1g" in args
    assert "--user=1000:1000" in args and "--workdir=/work" in args
    tmpfs = [a for a in args if a.startswith("--tmpfs=")]
    assert len(tmpfs) == 2 and all("size=" in t and "uid=1000,gid=1000" in t for t in tmpfs)
    assert args[-3:] == [DIGEST, "sleep", "infinity"]
    assert not any(a.startswith("--cap-add") for a in args)


def test_labels_are_all_present():
    # verifies: F-001/AC-02
    args = _args()
    for name in lb.REQUIRED_LABELS:
        assert any(a.startswith(f"--label={name}=") for a in args)
    assert f"--label={lb.MANAGED}=1" in args


def test_no_env_or_mounts_even_with_secret_in_process_env(monkeypatch):
    # verifies: F-001/AC-05
    monkeypatch.setenv("API_KEY", "s3cret-value")
    args = _args()
    assert not any(a in ("-e", "--env", "--env-file", "-v", "--volume", "--mount") or
                   a.startswith(("--env", "--volume", "--mount")) for a in args)
    assert "s3cret-value" not in " ".join(args)


def test_network_is_none_by_default():
    # verifies: F-001/AC-06
    assert "--network=none" in _args()


def test_pull_never():
    # verifies: F-001/AC-07
    assert "--pull=never" in _args()


def test_check_rejects_image_without_digest():
    # verifies: F-001/AC-07
    args = _args()
    args[-3] = "img:latest"
    with pytest.raises(da.RunArgsError):
        da.check_run_args(args)


# unit: tools.container_runner (docker_args)
def test_check_rejects_missing_pull_never():
    args = _args()
    args.remove("--pull=never")
    with pytest.raises(da.RunArgsError):
        da.check_run_args(args)


# unit: tools.container_runner (docker_args)
@pytest.mark.parametrize("uid,gid", [(0, 1000), (1000, 0)])
def test_root_is_rejected(uid, gid):
    with pytest.raises(da.RunArgsError):
        _args(uid=uid, gid=gid)


# unit: tools.container_runner (docker_args)
@pytest.mark.parametrize("extra", [
    ["-e", "A=1"], ["--env=A=1"], ["--env-file=/x"], ["-v", "/a:/b"], ["--volume=/a:/b"],
    ["--mount=type=bind,src=/a,dst=/b"], ["--privileged"], ["--cap-add=NET_ADMIN"],
    ["--device=/dev/fuse"], ["--network=host"], ["--volume=/var/run/docker.sock:/var/run/docker.sock"],
    ["--pid=host"],
])
def test_check_rejects_forbidden_arguments(extra):
    args = _args()
    args[1:1] = extra
    if extra == ["--network=host"]:
        args.remove("--network=none")
    with pytest.raises(da.RunArgsError):
        da.check_run_args(args)


# unit: tools.container_runner (docker_args)
@pytest.mark.parametrize("drop", [
    "--init", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
    "--pids-limit=256", "--workdir=/work",
])
# unit: tools.container_runner (docker_args)
def test_check_rejects_missing_hardening(drop):
    args = _args()
    args.remove(drop)
    with pytest.raises(da.RunArgsError):
        da.check_run_args(args)


# unit: tools.container_runner (docker_args)
def test_check_rejects_tmpfs_without_limit_and_missing_label():
    args = _args()
    unlimited = [a.split(",size=")[0] if a.startswith("--tmpfs=/tmp") else a for a in args]
    with pytest.raises(da.RunArgsError):
        da.check_run_args(unlimited)
    no_label = [a for a in args if not a.startswith(f"--label={lb.SANDBOX_ID}=")]
    with pytest.raises(da.RunArgsError):
        da.check_run_args(no_label)


# unit: tools.container_runner (docker_args)
def test_distinct_sandbox_ids_give_distinct_names_and_labels():
    one, two = _args(task_id="a/b", sandbox_id="1" * 32), _args(task_id="a:b", sandbox_id="2" * 32)
    assert one != two
    assert f"--name=container-runner-{'1' * 32}" in one and f"--name=container-runner-{'2' * 32}" in two
    assert f"--label={lb.TASK_ID}=a_b" in one and f"--label={lb.TASK_ID}=a_b" in two
    assert f"--label={lb.SANDBOX_ID}={'1' * 32}" in one


# unit: tools.container_runner (docker_args)
def test_runtime_flag_only_when_not_default():
    assert not any(a.startswith("--runtime") for a in _args())
    args = _args(Contract(DIGEST, 1, "1g", 256, 600, runtime="runsc"))
    assert "--runtime=runsc" in args and f"--label={lb.RUNTIME}=runsc" in args


# verifies: F-001/AC-14
def test_check_rejects_a_label_key_with_an_equals_sign():
    # F-001: "--label=container-runner.agent=x=y" must not pass as the key
    # container-runner.agent (the daemon may store "container-runner.agent=x").
    args = _args()
    smuggled = [f"--label={lb.AGENT}=x=y" if a.startswith(f"--label={lb.AGENT}=") else a for a in args]
    with pytest.raises(da.RunArgsError, match="must not contain '='"):
        da.check_run_args(smuggled)
