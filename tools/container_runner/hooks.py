"""Delegation hooks of the container runner (F-001 steps 1-7; ADR-004 decision 2).

``bind_child_sandbox`` runs in ``_ChildRun.seed_workspace``, before the child's first tool, and
``release_child_sandbox`` in ``_ChildRun.cleanup``, on every path. With
``delegation.container_runner.enabled`` off both are inert and do not import ``lifecycle``,
``policy`` or Docker (AC-01).
"""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from typing import Any, Callable

from tools.container_runner.capacity import AlwaysGrant
from tools.container_runner.config import is_enabled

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
    policy: Any
    sandbox: Any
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
    if binding is not None:
        _release(binding)


def _bind(child: Any, task_id: str) -> None:
    from tools.container_runner import lifecycle
    from tools.container_runner.config import load_runner_config
    from tools.container_runner.contract import ContractError, contract_from_config
    from tools.container_runner.docker_args import WORKDIR
    from tools.container_runner.policy import BACKEND_NAME, PolicyError, TaskEnvironment, build_child_policy
    from tools.container_runner.reaper import ensure_reaper_started
    from tools.terminal_scope import set_terminal_scope
    from tools.terminal_tool import register_task_env_overrides
    from tools.terminal_tool_config import home_profile_name

    with _lock:
        if task_id in _bindings:
            raise PolicyError(f"task {task_id} already has a sandbox")
    try:
        policy = build_child_policy(child)
        contract = contract_from_config(load_runner_config())
    except (PolicyError, ContractError) as exc:
        logger.error("container_runner: child rejected task_id=%s category=%s error=%s",
                     task_id, type(exc).__name__, exc)
        raise
    agent = home_profile_name()
    _ensure_provider()
    sandbox = lifecycle.create_sandbox(contract, agent=agent, subagent=SUBAGENT_TYPE, task_id=task_id,
                                       capacity=_CAPACITY, uid=os.getuid(), gid=os.getgid())
    binding = _Binding(task_id, policy, sandbox)
    with _lock:
        _bindings[task_id] = binding
    try:
        ensure_reaper_started(agent)
        policy.bind(TaskEnvironment(sandbox, timeout=contract.timeout_seconds))
        # An env_type override gives the child its own terminal cache key instead of the parent's alias.
        register_task_env_overrides(task_id, {"env_type": BACKEND_NAME, "cwd": WORKDIR})
        binding.token = set_terminal_scope(policy)
    except BaseException:
        with _lock:
            _bindings.pop(task_id, None)
        _release(binding)
        raise
    logger.info("container_runner: child bound task_id=%s sandbox_id=%s", task_id, sandbox.sandbox_id)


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
    from tools.terminal_scope import reset_terminal_scope
    from tools.terminal_tool import clear_task_env_overrides
    from tools.terminal_tool_lifecycle import cleanup_vm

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
