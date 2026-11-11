"""F-001: create/destroy the per-task container around a delegated child, on top of upstream's docker backend.

``prepare`` binds the child's own terminal policy and image override (so ``_resolve_container_task_id`` gives it a
key of its own) and brings the container up; ``release`` destroys it on every path. Both are idempotent and
``release`` never raises: it runs in a ``finally``.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

from tools.container_runner.config import ContainerRunnerError, is_enabled, validated_image
from tools.container_runner.policy import (
    ChildScope, SANDBOX_CWD, build_child_scope, routed_profile_home)
from tools.container_runner import verify

logger = logging.getLogger(__name__)

_DOCKER_CALL_TIMEOUT_S = 30
_TEARDOWN_WAIT_S = 30.0
_CREATION_WAIT_S = 30.0
_SWEEP_ATTEMPTS = 3


@dataclass
class _Sandbox:
    task_id: str
    scope: ChildScope
    token: Any
    sandbox_id: str
    key: str = ""


_ACTIVE: dict[str, _Sandbox] = {}
_ACTIVE_LOCK = threading.Lock()


def prepare(child: Any, task_id: str) -> None:
    """Give *task_id* its own container. No-op with the flag off; raises ``ContainerRunnerError`` (fail closed,
    nothing left registered) when it cannot."""
    if not is_enabled():
        return
    with _ACTIVE_LOCK:
        if task_id in _ACTIVE:
            return
    image = validated_image()
    if routed_profile_home(child) is not None:
        # delegated_profile_scope would replace our terminal scope with that profile's own policy.
        raise ContainerRunnerError("container runner does not support profile-routed subagents")
    from tools.delegate_tool_config import _get_worktree_isolation

    if _get_worktree_isolation():
        raise ContainerRunnerError("container runner is incompatible with delegation.worktree_isolation")
    verify.require_no_credential_mounts()
    verify.require_no_egress_proxy()
    verify.require_no_env_passthrough()
    _require_local_image(image)

    from tools.terminal_scope import set_terminal_scope
    from tools.terminal_tool import register_task_env_overrides

    sandbox_id = uuid.uuid4().hex  # unique per prepare: task ids can share a (truncated) label prefix
    scope = build_child_scope(image, task_id, _agent_label(), sandbox_id)
    sandbox = _Sandbox(task_id, scope, set_terminal_scope(scope), sandbox_id)
    with _ACTIVE_LOCK:
        _ACTIVE[task_id] = sandbox
    try:
        # Image override => own key; the in-sandbox cwd replaces the host cwd upstream seeded for the child.
        register_task_env_overrides(task_id, {"docker_image": image, "cwd": SANDBOX_CWD})
        from tools.terminal_tool import _resolve_container_task_id

        sandbox.key = _resolve_container_task_id(task_id)
        from tools.terminal_tool_lifecycle import ensure_task_env

        env = ensure_task_env(task_id)
        if env is None:  # swallows the cause; it is in the log
            raise ContainerRunnerError(f"could not create the sandbox container for task {task_id}")
        verify.close_env_passthrough(env)
        # Passthrough registered while the env was being created may already be in its session snapshot.
        verify.require_no_env_passthrough()
        _verify_sandbox(sandbox, image)
    except BaseException:
        release(task_id)
        raise
    logger.info("container runner: sandbox ready task=%s key=%s image=%s", task_id, sandbox.key, image)


def release(task_id: str, *, close_deferred: bool = False) -> None:
    """Destroy the task's container (``docker rm``), drop its overrides and restore the parent's scope.
    Safe to call twice and for a task that never prepared. With *close_deferred* the child's worker thread may
    still be unwinding: its scope is poisoned first so it can neither recreate the sandbox nor reach another."""
    with _ACTIVE_LOCK:
        sandbox = _ACTIVE.pop(task_id, None)
    if sandbox is None:
        return
    if close_deferred:
        logger.warning("container runner: releasing task=%s while its worker is still running", task_id)
    env = _step(task_id, "lookup", _active_env, task_id)
    sandbox.scope.close()
    _step(task_id, "destroy", _destroy, sandbox, env)
    _step(task_id, "sweep", _remove_labeled, sandbox)
    from tools.terminal_tool import clear_task_env_overrides

    _step(task_id, "overrides", clear_task_env_overrides, task_id)
    _step(task_id, "scope", _restore_scope, sandbox)


def _verify_sandbox(sandbox: _Sandbox, image: str) -> None:
    verify.verify_sandbox(lambda argv: _docker_run(_docker(), argv), sandbox.sandbox_id, image)


def _step(task_id: str, what: str, fn: Any, *args: Any) -> Any:
    """Run one release step; a failure is logged with the task id and never stops the remaining steps."""
    try:
        return fn(*args)
    except Exception:  # boundary: release runs in a finally and must finish every step
        logger.exception("container runner: release step %r failed for task=%s", what, task_id)
        return None


def _active_env(task_id: str) -> Any:
    from tools.terminal_tool_lifecycle import get_active_env

    return get_active_env(task_id)


def _destroy(sandbox: _Sandbox, env: Any) -> None:
    from tools.terminal_tool_lifecycle import cleanup_vm

    with _creation_barrier(sandbox.key):
        cleanup_vm(sandbox.key, force_remove=True)
    wait = getattr(env, "wait_for_cleanup", None)
    if callable(wait) and not wait(timeout=_TEARDOWN_WAIT_S):
        logger.error("container runner: teardown of task=%s did not finish in %ss", sandbox.task_id, _TEARDOWN_WAIT_S)


@contextmanager
def _creation_barrier(key: str) -> Iterator[None]:
    """Hold upstream's per-key creation lock so a creation already in flight registers (and is destroyed)
    before the sweep. Bounded: a wedged creator is logged, never waited on forever."""
    from tools.terminal_tool import _creation_locks, _creation_locks_lock

    with _creation_locks_lock:
        lock = _creation_locks.setdefault(key, threading.Lock())
    acquired = lock.acquire(timeout=_CREATION_WAIT_S)
    if not acquired:
        logger.error("container runner: creation of key=%s still in flight after %ss", key, _CREATION_WAIT_S)
    try:
        yield
    finally:
        if acquired:
            lock.release()


def _docker() -> str:
    from tools.environments.docker import find_docker

    return find_docker() or "docker"


def _remove_labeled(sandbox: _Sandbox) -> None:
    """Authoritative check: no container of this sandbox survives (``dockerai.managed=1`` + its unique sandbox id)."""
    docker = _docker()
    listing = ["ps", "-a", "-q", "--filter", "label=dockerai.managed=1",
               "--filter", f"label=dockerai.sandbox-id={sandbox.sandbox_id}"]
    for _ in range(_SWEEP_ATTEMPTS):
        found = _docker_run(docker, listing)
        ids = found.stdout.split()
        if not ids:
            return
        _docker_run(docker, ["rm", "-f", *ids])
    raise ContainerRunnerError(f"container(s) of task {sandbox.task_id} survived {_SWEEP_ATTEMPTS} removal attempts")


def _docker_run(docker: str, argv: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([docker, *argv], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL,
                              timeout=_DOCKER_CALL_TIMEOUT_S, check=False)
    except (subprocess.SubprocessError, OSError) as exc:
        raise ContainerRunnerError(f"docker {argv[0]} failed: {exc}") from exc


def _require_local_image(image: str) -> None:
    """Fail before anything is created when the image is not local: the runner never pulls, and upstream's
    cgroup probe (`docker run --rm <image>`) would otherwise pull it implicitly."""
    result = _docker_run(_docker(), ["image", "inspect", "--format", "{{.Id}}", image])
    if result.returncode != 0:
        raise ContainerRunnerError(
            f"image {image} is not available locally (the runner never pulls) or the docker daemon is unreachable: "
            f"{result.stderr.strip()[:300]}")


def _agent_label() -> str:
    from tools.terminal_tool_config import home_profile_name

    return home_profile_name()


def _restore_scope(sandbox: _Sandbox) -> None:
    # Same thread and Context as prepare: _run_single_child calls seed_workspace and cleanup in one function.
    from tools.terminal_scope import reset_terminal_scope

    reset_terminal_scope(sandbox.token)
