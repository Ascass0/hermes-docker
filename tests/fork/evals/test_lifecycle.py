import asyncio
import os

import pytest

from tests.fork.evals.helpers import CountingCapacity, container_exists, inspect_container, new_sandbox, sh
from tools.container_runner.lifecycle import SandboxError
from tools.container_runner.sandbox import ContainerEnvironment

# F-001: real Docker evals of the sandbox lifecycle.


def test_container_exists_with_digest_labels_and_hardening(eval_image, socket_proxy):
    # verifies: F-001/AC-02
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="lifecycle-inspect")
    try:
        info = inspect_container(sandbox.container_id)
        assert info["State"]["Running"] is True
        assert info["Config"]["Image"] == eval_image
        labels = info["Config"]["Labels"]
        assert labels["container-runner.managed"] == "1"
        assert labels["container-runner.kind"] == "subagent"
        assert labels["container-runner.agent"] == "fork-eval"
        assert labels["container-runner.task-id"] == "lifecycle-inspect"
        assert labels["container-runner.sandbox-id"] == sandbox.sandbox_id
        assert {"container-runner.subagent", "container-runner.engine", "container-runner.runtime"} <= set(labels)
        host = info["HostConfig"]
        assert host["CapDrop"] == ["ALL"]
        assert any(opt.startswith("no-new-privileges") for opt in host["SecurityOpt"])
        assert host["PidsLimit"] == 128
        assert host["Memory"] == 256 * 1024 * 1024
        assert host["NanoCpus"] == 10**9
        assert host["Init"] is True
        assert host["ReadonlyRootfs"] is True
        assert host["NetworkMode"] == "none"
        assert info["Config"]["User"] == f"{os.getuid()}:{os.getgid()}"
        assert not info["Config"]["Env"] or all("=" in entry for entry in info["Config"]["Env"])
    finally:
        sandbox.destroy()


def test_container_removed_and_permit_released_after_success(eval_image, socket_proxy):
    # verifies: F-001/AC-03
    capacity = CountingCapacity()
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="lifecycle-ok", capacity=capacity)
    assert container_exists(sandbox)
    assert sh(sandbox, "echo ok").stdout.strip() == "ok"
    sandbox.destroy()
    assert not container_exists(sandbox)
    assert (capacity.acquired, capacity.released) == (1, 1)
    sandbox.destroy()
    assert capacity.released == 1


def test_container_removed_after_tool_error(eval_image, socket_proxy):
    # verifies: F-001/AC-03
    capacity = CountingCapacity()
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="lifecycle-error", capacity=capacity)
    try:
        assert sh(sandbox, "exit 7").returncode == 7
    finally:
        sandbox.destroy()
    assert not container_exists(sandbox)
    assert capacity.released == 1


def test_container_removed_after_exec_timeout(eval_image, socket_proxy):
    # verifies: F-001/AC-03
    capacity = CountingCapacity()
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="lifecycle-timeout", capacity=capacity)
    try:
        with pytest.raises(SandboxError, match="timed out"):
            sh(sandbox, "sleep 60", timeout=1)
    finally:
        sandbox.destroy()
    assert not container_exists(sandbox)
    assert capacity.released == 1


def test_container_removed_after_cancellation(eval_image, socket_proxy):
    # verifies: F-001/AC-03
    capacity = CountingCapacity()
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="lifecycle-cancel", capacity=capacity)
    with pytest.raises(asyncio.CancelledError):
        try:
            sh(sandbox, "true")
            raise asyncio.CancelledError()
        finally:
            sandbox.destroy()
    assert not container_exists(sandbox)
    assert capacity.released == 1


def test_container_environment_runs_inside_and_cleanup_removes(eval_image, socket_proxy):
    # verifies: F-001/AC-02, F-001/AC-03
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="lifecycle-env")
    env = ContainerEnvironment(sandbox, timeout=30)
    try:
        result = env.execute("pwd; id -u; echo data > note.txt; cat note.txt")
        assert result["returncode"] == 0
        lines = result["output"].split()
        assert lines == ["/work", str(os.getuid()), "data"]
    finally:
        env.cleanup()
    assert not container_exists(sandbox)
