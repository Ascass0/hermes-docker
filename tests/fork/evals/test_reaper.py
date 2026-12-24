import time

from tests.fork.evals.helpers import EVAL_AGENT, docker, inspect_container, new_sandbox
from tools.container_runner import labels
from tools.container_runner.docker_cli import docker_runner
from tools.container_runner.reaper import reap_orphans

# F-001: the reaper (through the proxy; the helpers observe the daemon directly)
# removes only this agent's inactive, old, managed containers.

OTHER_AGENT = "fork-eval-other"


def _manual(image: str, agent: str, tag: str) -> str:
    sandbox_id = labels.new_sandbox_id()
    found = labels.build_labels(agent=agent, subagent="default", task_id=tag, sandbox_id=sandbox_id,
                                engine="local", runtime="default")
    args = ["run", "-d", "--pull=never", "--network=none", f"--name=container-runner-evals-{sandbox_id}"]
    args += [f"--label={key}={value}" for key, value in found.items()]
    result = docker(*args, image, "sleep", "infinity")
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _exists(container_id: str) -> bool:
    return inspect_container(container_id) is not None


def test_reaper_removes_old_orphan_and_spares_active_and_foreign(eval_image, socket_proxy):
    # verifies: F-001/AC-12
    through_proxy = docker_runner(socket_proxy)
    orphan = _manual(eval_image, EVAL_AGENT, "orphan")
    foreign = _manual(eval_image, OTHER_AGENT, "foreign")
    active = new_sandbox(eval_image, docker_host=socket_proxy, task_id="reaper-active")
    try:
        removed = reap_orphans(EVAL_AGENT, run=through_proxy, grace_seconds=0)
        assert orphan in removed
        assert not _exists(orphan)
        assert active.container_id not in removed
        assert _exists(active.container_id)
        assert _exists(foreign)
    finally:
        active.destroy()
        docker("rm", "-f", foreign)
        docker("rm", "-f", orphan)


def test_reaper_spares_orphan_younger_than_grace(eval_image, socket_proxy):
    # verifies: F-001/AC-12
    through_proxy = docker_runner(socket_proxy)
    young = _manual(eval_image, EVAL_AGENT, "young")
    try:
        assert young not in reap_orphans(EVAL_AGENT, run=through_proxy, grace_seconds=3600, now=time.time)
        assert _exists(young)
        assert young in reap_orphans(EVAL_AGENT, run=through_proxy, grace_seconds=3600,
                                         now=lambda: time.time() + 7200)
        assert not _exists(young)
    finally:
        docker("rm", "-f", young)
