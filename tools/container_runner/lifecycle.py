"""Create, exec into and destroy the per-task sandbox (F-001 steps 2, 5-7; ADR-004).

Every failure fails closed: whatever was created is removed, the permit is released and the
caller gets ``SandboxError``; there is never a fallback to another environment (FM-01, FM-02).
"""

from __future__ import annotations

import functools
import json
import logging
import re
import subprocess
import threading
from typing import Any, Callable, Sequence

from tools.container_runner import registry
from tools.container_runner.capacity import CapacityProvider
from tools.container_runner.contract import Contract
from tools.container_runner.docker_args import NAME_PREFIX, WORKDIR, build_run_args
from tools.container_runner.docker_cli import DockerUnavailable, run_bounded, run_docker
from tools.container_runner.labels import build_labels, new_sandbox_id
from tools.container_runner.verify import verify_container

logger = logging.getLogger(__name__)

DOCKER_TIMEOUT_SECONDS = 60
DRAIN_TIMEOUT_SECONDS = 30
MAX_EXEC_OUTPUT_BYTES = 8 * 1024 * 1024
_CONTAINER_ID_RE = re.compile(r"^[0-9a-f]{64}$")
_GONE = "No such container"

Run = Callable[..., subprocess.CompletedProcess]


class SandboxError(RuntimeError):
    """The sandbox could not be created, verified, used or removed; the task must fail."""


class SandboxClosed(SandboxError):
    """The sandbox was destroyed; nothing may run in it any more (FM-05)."""


class Sandbox:
    """A verified, running task container. ``destroy`` is idempotent and closes it for good."""

    def __init__(self, container_id: str, sandbox_id: str, *, permit: Any, capacity: CapacityProvider,
                 task_id: str = "", run: Run = run_docker, drain_timeout: float = DRAIN_TIMEOUT_SECONDS):
        self.container_id = container_id
        self.sandbox_id = sandbox_id
        self.task_id = task_id
        self._permit = permit
        self._capacity = capacity
        self._run = run
        self._drain_timeout = drain_timeout
        self._cond = threading.Condition()
        self._active = 0
        self._closed = False
        self._removed = False
        self._destroying = False
        self._released = False

    @property
    def closed(self) -> bool:
        with self._cond:
            return self._closed

    def exec(self, cmd_args: Sequence[str], *, stdin: str | None = None,
             timeout: float) -> subprocess.CompletedProcess:
        """``docker exec`` without any environment option; stdin is never inherited from the agent (AC-05)."""
        if not cmd_args or not all(isinstance(arg, str) for arg in cmd_args):
            raise SandboxError("exec needs a non-empty list of string arguments")
        with self._cond:
            if self._closed:
                logger.warning("container_runner: exec on a closed sandbox sandbox_id=%s task_id=%s",
                               self.sandbox_id, self.task_id)
                raise SandboxClosed(f"sandbox {self.sandbox_id} is closed")
            self._active += 1
        try:
            # An explicit input keeps -i off the agent's own stdin; the output is capped per stream.
            runner = functools.partial(run_bounded, input=stdin if stdin is not None else "",
                                       max_bytes=MAX_EXEC_OUTPUT_BYTES)
            return self._run(["exec", "-i", f"--workdir={WORKDIR}", self.container_id, *cmd_args],
                             timeout=timeout, runner=runner)
        except subprocess.TimeoutExpired as exc:
            logger.warning("container_runner: exec timed out sandbox_id=%s task_id=%s timeout=%s",
                           self.sandbox_id, self.task_id, timeout)
            raise SandboxError(f"exec in sandbox {self.sandbox_id} timed out after {timeout}s") from exc
        except (OSError, DockerUnavailable) as exc:
            logger.error("container_runner: exec could not run sandbox_id=%s task_id=%s category=%s error=%s",
                         self.sandbox_id, self.task_id, type(exc).__name__, exc)
            raise SandboxError(f"exec in sandbox {self.sandbox_id} could not run: {exc}") from exc
        finally:
            with self._cond:
                self._active -= 1
                self._cond.notify_all()

    def destroy(self) -> None:
        """Close, wait for running execs (bounded), ``rm -f``, unregister and release the permit."""
        with self._cond:
            self._closed = True
            if self._removed or self._destroying:
                return
            self._destroying = True
            if not self._cond.wait_for(lambda: self._active == 0, timeout=self._drain_timeout):
                logger.warning("container_runner: removing sandbox_id=%s task_id=%s with exec still running",
                               self.sandbox_id, self.task_id)
        removed = False
        try:
            removed = remove_container(self._run, self.sandbox_id)
        finally:
            self._finalize(removed)
        if not removed:
            raise SandboxError(f"could not remove sandbox {self.sandbox_id}; the reaper will retry")
        logger.info("container_runner: sandbox destroyed sandbox_id=%s task_id=%s", self.sandbox_id, self.task_id)

    def _finalize(self, removed: bool) -> None:
        """Unregister and release the permit exactly once; a failed ``rm`` stays retryable."""
        registry.unregister(self.sandbox_id)
        with self._cond:
            self._destroying = False
            self._removed = removed
            release = not self._released
            self._released = True
        if release:
            self._capacity.release(self._permit)


def remove_container(run: Run, sandbox_id: str) -> bool:
    """``docker rm -f`` by the deterministic name; True when the container is gone."""
    try:
        result = run(["rm", "-f", f"{NAME_PREFIX}{sandbox_id}"], timeout=DOCKER_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError, DockerUnavailable):
        logger.exception("container_runner: docker rm failed sandbox_id=%s", sandbox_id)
        return False
    if result.returncode == 0 or _GONE in (result.stderr or ""):
        return True
    logger.error("container_runner: docker rm failed sandbox_id=%s stderr=%s", sandbox_id, (result.stderr or "").strip())
    return False


def create_sandbox(contract: Contract, *, agent: str, subagent: str, task_id: str,
                   capacity: CapacityProvider, uid: int, gid: int, run: Run = run_docker) -> Sandbox:
    """Acquire, build, ``docker run``, inspect, verify and register; any failure rolls back (AC-02, AC-08)."""
    sandbox_id = new_sandbox_id()
    try:
        permit = capacity.acquire(agent, contract.engine)
    except Exception as exc:
        raise SandboxError("no capacity permit for the sandbox") from exc
    started = False
    try:
        labels = build_labels(agent=agent, subagent=subagent, task_id=task_id, sandbox_id=sandbox_id,
                              engine=contract.engine, runtime=contract.runtime)
        args = build_run_args(contract, labels=labels, sandbox_id=sandbox_id, uid=uid, gid=gid)
        # Registered before docker run: a slow creation must not look like an orphan to the reaper.
        registry.register(sandbox_id)
        started = True
        container_id = _checked_stdout(run(args, timeout=DOCKER_TIMEOUT_SECONDS), "docker run").strip()
        if not _CONTAINER_ID_RE.match(container_id):
            raise SandboxError("docker run did not return a container id")
        inspect = _inspect(run, container_id)
        verify_container(inspect, contract=contract, labels=labels, sandbox_id=sandbox_id, uid=uid, gid=gid,
                         image_env=_image_env(run, contract.image))
    except BaseException as exc:
        try:
            _rollback(run, capacity, permit, sandbox_id, started)
        except Exception:  # boundary: the creation failure below is the cause that must surface
            logger.exception("container_runner: rollback failed sandbox_id=%s task_id=%s", sandbox_id, task_id)
        if isinstance(exc, Exception):
            logger.error("container_runner: sandbox creation failed sandbox_id=%s task_id=%s error=%s",
                         sandbox_id, task_id, exc)
            raise SandboxError(f"sandbox creation failed: {exc}") from exc
        raise
    logger.info("container_runner: sandbox created sandbox_id=%s task_id=%s", sandbox_id, task_id)
    return Sandbox(container_id, sandbox_id, permit=permit, capacity=capacity, task_id=task_id, run=run)


def _checked_stdout(result: subprocess.CompletedProcess, step: str) -> str:
    if result.returncode != 0:
        raise SandboxError(f"{step} failed (exit {result.returncode}): {(result.stderr or '').strip()}")
    return result.stdout or ""


def _inspect(run: Run, container_id: str) -> dict:
    raw = _checked_stdout(run(["inspect", "--type=container", container_id], timeout=DOCKER_TIMEOUT_SECONDS),
                          "docker inspect")
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise SandboxError("docker inspect returned invalid JSON") from exc
    if not isinstance(parsed, list) or len(parsed) != 1 or not isinstance(parsed[0], dict):
        raise SandboxError("docker inspect did not return exactly one container")
    return parsed[0]


def _image_env(run: Run, image: str) -> list[str]:
    raw = _checked_stdout(run(["image", "inspect", "--format={{json .Config.Env}}", image],
                              timeout=DOCKER_TIMEOUT_SECONDS), "docker image inspect")
    try:
        env = json.loads(raw) or []
    except ValueError as exc:
        raise SandboxError("docker image inspect returned invalid JSON") from exc
    if not isinstance(env, list):
        raise SandboxError("docker image inspect did not return a list of variables")
    return [str(entry) for entry in env]


def _rollback(run: Run, capacity: CapacityProvider, permit: Any, sandbox_id: str, started: bool) -> None:
    try:
        if started:
            remove_container(run, sandbox_id)
    finally:
        registry.unregister(sandbox_id)
        capacity.release(permit)
