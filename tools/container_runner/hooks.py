"""Delegation hooks of the container runner (F-001 steps 1-7; ADR-004 decision 2).

``bind_child_sandbox`` runs in ``_ChildRun.seed_workspace``, before the child's first tool, and
``release_child_sandbox`` in ``_ChildRun.cleanup``, on every path. With
``delegation.container_runner.enabled`` off both are inert and do not import ``lifecycle``,
``policy`` or Docker (AC-01).
"""

from __future__ import annotations

import logging
import os
import sys
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Optional

from terminal_backends.terminal_scope import get_terminal_scope
from tools.container_runner.capacity import AlwaysGrant
from tools.container_runner.config import is_enabled

if TYPE_CHECKING:
    from tools.container_runner.contract import Contract
    from tools.container_runner.lifecycle import Sandbox
    from tools.container_runner.policy import ChildPolicy

logger = logging.getLogger(__name__)

# Until F-003 carries the subagent type to the child.
SUBAGENT_TYPE = "default"

_CAPACITY = AlwaysGrant()
_lock = threading.Lock()
_bindings: dict[str, "_Binding"] = {}
_provider: Any = None


@dataclass
class _Binding:
    task_id: str
    policy: "ChildPolicy"
    sandbox: "Sandbox"
    token: Any = None


def bind_child_sandbox(run: Any) -> None:
    """Create the child's sandbox and route its terminal to it; raises (fail closed) when it cannot."""
    if not is_enabled():
        return
    _bind(run.child, run.child_task_id)


def release_child_sandbox(run: Any) -> None:
    """Poison the child's policy, then destroy its sandbox and drop its registrations. Never raises."""
    with _lock:
        binding = _bindings.pop(run.child_task_id, None)
    if binding is None:
        return
    try:
        _release(binding)
    except Exception:  # boundary: the caller's cleanup must continue whatever fails here
        logger.exception("container_runner: release failed task_id=%s sandbox_id=%s",
                         binding.task_id, binding.sandbox.sandbox_id)


def _bind(child: Any, task_id: str) -> None:
    from tools.container_runner.policy import PolicyError

    with _lock:
        duplicate = task_id in _bindings
    if duplicate:
        logger.error("container_runner: child rejected task_id=%s category=PolicyError error=already bound", task_id)
        raise PolicyError(f"task {task_id} already has a sandbox")
    policy, contract = _prepare(child, task_id)
    _ensure_provider()
    binding = _create(policy, contract, task_id)
    try:
        _activate(binding, contract)
    except BaseException:
        with _lock:
            _bindings.pop(task_id, None)
        _release(binding)
        raise
    logger.info("container_runner: child bound task_id=%s sandbox_id=%s", task_id, binding.sandbox.sandbox_id)


def device_refusal(task_id: Any) -> Optional[str]:
    """Why a tool call may not leave for another device; None outside a sandboxed child (AC-15).

    Checks the policy in context as well as the live bindings: a straggler worker keeps the closed
    policy after its binding is gone, and a thread without the context still carries the task id.
    """
    policy = sys.modules.get("tools.container_runner.policy")  # never imported while the runner is off
    scope = get_terminal_scope()
    if task_id not in _bindings and not (policy and isinstance(scope, policy.ChildPolicy)):
        return None
    logger.warning("container_runner: device call refused task_id=%s", task_id)
    return "This subagent runs in a task container and cannot act on another device. Omit the device argument."


def _prepare(child: Any, task_id: str) -> tuple["ChildPolicy", "Contract"]:
    """Validate the child's policy and the contract before anything is created (FM-01, FM-03, FM-04)."""
    from tools.container_runner.config import load_runner_config
    from tools.container_runner.contract import ContractError, contract_from_config
    from tools.container_runner.policy import PolicyError, build_child_policy

    try:
        return build_child_policy(child), contract_from_config(load_runner_config())
    except (PolicyError, ContractError) as exc:
        logger.error("container_runner: child rejected task_id=%s category=%s error=%s",
                     task_id, type(exc).__name__, exc)
        raise


def _create(policy: "ChildPolicy", contract: "Contract", task_id: str) -> _Binding:
    from tools.container_runner import lifecycle
    from terminal_backends.config import home_profile_name

    sandbox = lifecycle.create_sandbox(contract, agent=home_profile_name(), subagent=SUBAGENT_TYPE,
                                       task_id=task_id, capacity=_CAPACITY, uid=os.getuid(), gid=os.getgid())
    binding = _Binding(task_id, policy, sandbox)
    with _lock:
        _bindings[task_id] = binding
    return binding


def _activate(binding: _Binding, contract: "Contract") -> None:
    """Start the reaper and route the child's terminal to its sandbox."""
    from tools.container_runner.docker_args import WORKDIR
    from tools.container_runner.docker_cli import docker_runner
    from tools.container_runner.policy import BACKEND_NAME
    from tools.container_runner.reaper import ensure_reaper_started
    from tools.container_runner.sandbox import ContainerEnvironment
    from terminal_backends.terminal_scope import set_terminal_scope
    from tools.terminal_tool import register_task_env_overrides
    from terminal_backends.config import home_profile_name

    ensure_reaper_started(home_profile_name(), run=docker_runner(contract.docker_host))
    binding.policy.bind(ContainerEnvironment(binding.sandbox, timeout=contract.timeout_seconds, owns_sandbox=False))
    # An env_type override gives the child its own terminal cache key instead of the parent's alias.
    register_task_env_overrides(binding.task_id, {"env_type": BACKEND_NAME, "cwd": WORKDIR})
    binding.token = set_terminal_scope(binding.policy)


def _ensure_provider() -> None:
    global _provider
    from agent.terminal_env_registry import register_provider
    from tools.container_runner.policy import SandboxTerminalProvider

    with _lock:
        if _provider is None:
            _provider = SandboxTerminalProvider()
            register_provider(_provider)


def _release(binding: _Binding) -> None:
    """FM-05: the policy is poisoned before the sandbox goes, so a straggler worker fails on its next use."""
    from terminal_backends.terminal_scope import reset_terminal_scope
    from tools.terminal_tool import clear_task_env_overrides
    from terminal_backends.lifecycle import cleanup_vm

    env_keys = binding.policy.close()
    _step(binding, "destroy", binding.sandbox.destroy)
    for key in env_keys:
        _step(binding, "cache", cleanup_vm, key)
    _step(binding, "overrides", clear_task_env_overrides, binding.task_id)
    if binding.token is not None:
        _step(binding, "scope", reset_terminal_scope, binding.token)
    logger.info("container_runner: child released task_id=%s sandbox_id=%s",
                binding.task_id, binding.sandbox.sandbox_id)


def _step(binding: _Binding, what: str, fn: Callable[..., Any], *args: Any) -> None:
    try:
        fn(*args)
    except Exception:  # boundary: release runs in a finally and must finish every step
        logger.exception("container_runner: release step %s failed task_id=%s sandbox_id=%s",
                         what, binding.task_id, binding.sandbox.sandbox_id)
