"""Real-Docker helpers shared by the F-001 mechanism evals."""

from __future__ import annotations

import json
import os
import subprocess
import time
from typing import Callable

from tools.container_runner.capacity import AlwaysGrant
from tools.container_runner.contract import Contract
from tools.container_runner.docker_args import NAME_PREFIX
from tools.container_runner.lifecycle import Sandbox, create_sandbox

EVAL_AGENT = "fork-eval"
EVAL_LABEL = f"label=container-runner.agent={EVAL_AGENT}"
POLL_SECONDS = 10


# Harness vs runner: `docker()` and the inspect/exists helpers talk straight to the daemon. They are the
# observers of the evals and never run the runner's operations; the runner itself only gets `docker_host`.
def docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=False)


def inspect_container(ref: str) -> dict | None:
    result = docker("inspect", "--type=container", ref)
    return json.loads(result.stdout)[0] if result.returncode == 0 else None


def container_exists(sandbox: Sandbox) -> bool:
    return inspect_container(f"{NAME_PREFIX}{sandbox.sandbox_id}") is not None


def wait_until(predicate: Callable[[], bool], seconds: float = POLL_SECONDS) -> bool:
    """Bounded polling; no fixed sleeps."""
    deadline = time.monotonic() + seconds
    while True:
        if predicate():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def make_contract(image: str, **overrides) -> Contract:
    fields = dict(image=image, cpus=1.0, memory="256m", pids_limit=128, timeout_seconds=30)
    fields.update(overrides)
    return Contract(**fields)


class CountingCapacity(AlwaysGrant):
    def __init__(self):
        self.acquired = 0
        self.released = 0

    def acquire(self, agent, engine, weight=1):
        self.acquired += 1
        return super().acquire(agent, engine, weight)

    def release(self, permit):
        self.released += 1


def new_sandbox(image: str, *, docker_host: str, task_id: str = "eval-task", agent: str = EVAL_AGENT,
                capacity=None, **contract_overrides) -> Sandbox:
    return create_sandbox(make_contract(image, docker_host=docker_host, **contract_overrides), agent=agent, subagent="default",
                          task_id=task_id, capacity=capacity or AlwaysGrant(),
                          uid=os.getuid(), gid=os.getgid())


def sh(sandbox: Sandbox, script: str, timeout: float = 30):
    return sandbox.exec(["bash", "-c", script], timeout=timeout)
