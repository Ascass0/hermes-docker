"""Terminal policy of a sandboxed child (F-001 FM-03, FM-04, FM-05; ADR-004).

The child runs under a ``TERMINAL_*`` scope of its own whose backend is the sandbox provider below.
The provider never creates anything: it hands back the environment of the sandbox the release hook
owns, so a closed policy can neither recreate the container nor fall back to the agent's backend.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from agent.terminal_env_provider import TerminalEnvironmentProvider
from tools.container_runner.docker_args import WORKDIR
from tools.container_runner.lifecycle import SandboxClosed
from tools.container_runner.sandbox import ContainerEnvironment
from tools.terminal_scope import TerminalPolicyRefusal, TerminalPolicyUnavailable, get_terminal_scope

BACKEND_NAME = "dockerai_sandbox"
_INHERITED_KEYS = ("TERMINAL_TIMEOUT",)


class PolicyError(RuntimeError):
    """No safe policy for the child; the task fails before any container exists."""


class PolicyClosed(SandboxClosed, TerminalPolicyUnavailable):
    """Raised by every use of a closed child policy; also a policy failure for upstream's handlers."""


class ChildPolicy(Mapping):
    """Complete ``TERMINAL_*`` policy of one child, bound to its sandbox environment.

    Worker threads share this object through their copied context, so ``close`` is visible to a
    worker that outlives its task: every later read raises ``PolicyClosed``.
    """

    def __init__(self, values: Mapping[str, str]):
        self._values = dict(values)
        self._lock = threading.Lock()
        self._closed = False
        self._environment: Any = None
        self._env_keys: set[str] = set()

    @property
    def closed(self) -> bool:
        return self._closed

    def _check_open(self) -> None:
        if self._closed:
            raise PolicyClosed("the task's sandbox was released")

    def __getitem__(self, key: str) -> str:
        self._check_open()
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        self._check_open()
        return iter(tuple(self._values))

    def __len__(self) -> int:
        self._check_open()
        return len(self._values)

    def bind(self, environment: Any) -> None:
        with self._lock:
            self._check_open()
            self._environment = environment

    def environment(self, env_key: str) -> Any:
        """The bound environment for a terminal cache key; never a new one."""
        with self._lock:
            self._check_open()
            if self._environment is None:
                raise PolicyClosed("no sandbox environment is bound to this task")
            self._env_keys.add(env_key)
            return self._environment

    def close(self) -> frozenset[str]:
        """Poison the policy; returns the terminal cache keys that hold its environment."""
        with self._lock:
            self._closed = True
            return frozenset(self._env_keys)


class TaskEnvironment(ContainerEnvironment):
    """The task owns the sandbox (F-001 step 7): terminal cache evictions such as the idle reaper or
    the per-turn cleanup must not destroy it under a running child; the release hook does."""

    def cleanup(self) -> None:
        return None


class SandboxTerminalProvider(TerminalEnvironmentProvider):
    """Terminal backend selected only by a child's ``ChildPolicy``."""

    @property
    def name(self) -> str:
        return BACKEND_NAME

    @property
    def default_cwd(self) -> str:
        return WORKDIR

    def is_available(self) -> bool:
        scope = get_terminal_scope()
        return isinstance(scope, ChildPolicy) and not scope.closed

    def create_environment(self, *, cwd: str, timeout: int, task_id: str = "default", image: Any = None,
                           container_config: Any = None, **kwargs: Any) -> Any:
        scope = get_terminal_scope()
        if not isinstance(scope, ChildPolicy):
            raise PolicyClosed("no task sandbox is bound to this context")
        return scope.environment(task_id)


def build_child_policy(child: Any) -> ChildPolicy:
    """Fail closed on FM-03 and FM-04, then force the sandbox backend; nothing comes from the model."""
    agent_policy = _agent_policy()
    _reject_policy_overrides(child)
    values = {key: agent_policy[key] for key in _INHERITED_KEYS if key in agent_policy}
    values.update(TERMINAL_ENV=BACKEND_NAME, TERMINAL_CWD=WORKDIR)
    return ChildPolicy(values)


def _agent_policy() -> dict[str, str]:
    """FM-03: the policy in force for the agent; a refusal or a closed scope cannot be resolved."""
    try:
        scope = get_terminal_scope()
        if isinstance(scope, TerminalPolicyRefusal):
            raise PolicyError(f"the agent's terminal policy is unavailable: {scope.reason}")
        if scope is None:
            return {key: value for key, value in os.environ.items() if key.startswith("TERMINAL_")}
        return dict(scope)
    except TerminalPolicyUnavailable as exc:
        raise PolicyError("the agent's terminal policy cannot be resolved") from exc


def _reject_policy_overrides(child: Any) -> None:
    """FM-04: these settings install another terminal policy or workspace over the runner's."""
    from hermes_constants import get_hermes_home, hermes_home_key

    home = getattr(child, "_delegate_profile_home", None)
    # Same predicate as tools.delegate_tool_routes.delegated_profile_scope.
    if isinstance(home, (str, Path)) and hermes_home_key(home) != hermes_home_key(get_hermes_home()):
        raise PolicyError("a profile-routed subagent would run under that profile's terminal policy")
    from tools.delegate_tool import _get_worktree_isolation

    if _get_worktree_isolation():
        raise PolicyError("delegation.worktree_isolation is incompatible with the container runner")
    if _proxy_enabled():
        raise PolicyError("proxy.enabled is incompatible with the container runner")


def _proxy_enabled() -> bool:
    from hermes_cli.config import load_config_readonly

    try:
        proxy = load_config_readonly().get("proxy") or {}
    except Exception as exc:  # boundary: an unreadable config must not pass as "disabled"
        raise PolicyError("cannot read the proxy configuration") from exc
    return isinstance(proxy, dict) and bool(proxy.get("enabled"))
