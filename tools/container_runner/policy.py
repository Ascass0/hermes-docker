"""F-001: the per-child ``TERMINAL_*`` policy that makes the docker backend run one hardened container per task."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Optional

from tools.container_runner.config import ContainerRunnerError

# In-sandbox working directory (tmpfs /root under container_persistent=false); never a host path.
SANDBOX_CWD = "/root"


# Parent TERMINAL_* keys a child may inherit: resource limits and timeouts only. Everything else (mounts, env
# forwarding, network, snap compat, extra args, backend selection...) is dropped and falls to the scope default.
_INHERITED_KEYS = frozenset({
    "TERMINAL_CONTAINER_CPU", "TERMINAL_CONTAINER_MEMORY", "TERMINAL_CONTAINER_DISK", "TERMINAL_DOCKER_SHM_SIZE",
    "TERMINAL_TIMEOUT", "TERMINAL_LIFETIME_SECONDS",
})


def label_value(value: Optional[str]) -> str:
    """Docker-label-safe form (same rule as the docker backend: [A-Za-z0-9_.-], at most 63 chars)."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", value or "")[:63] or "unknown"


class ChildScope(dict):
    """Terminal policy of one child. ``close()`` poisons it: later reads raise, so a worker that outlives
    its task (timeout with ``close_deferred``) cannot plan a new sandbox from it. Worker threads hold
    this same object through their copied context, which is why closing it is visible to them."""

    closed = False

    def close(self) -> None:
        self.closed = True

    def get(self, key: str, default: Any = None) -> Any:
        self._check_open()
        return super().get(key, default)

    def __getitem__(self, key: str) -> Any:
        self._check_open()
        return super().__getitem__(key)

    def _check_open(self) -> None:
        if self.closed:
            from tools.terminal_scope import TerminalPolicyUnavailable

            raise TerminalPolicyUnavailable("container runner: the task's sandbox was released")


def _base_policy() -> dict[str, str]:
    """Policy in force for the parent: its scope, else the process ``TERMINAL_*`` env; a refusal fails closed."""
    from tools.terminal_scope import TerminalPolicyRefusal, get_terminal_scope

    scope = get_terminal_scope()
    if isinstance(scope, TerminalPolicyRefusal):
        raise ContainerRunnerError(f"terminal policy unavailable, refusing to start a sandbox: {scope.reason}")
    if scope is None:
        return {k: v for k, v in os.environ.items() if k.startswith("TERMINAL_")}
    return dict(scope)


def run_labels(task_id: str, agent: str, sandbox_id: str) -> list[str]:
    """``dockerai.*`` labels as ``--label k=v`` argv pairs (F-001 label table; engine/runtime need F-010)."""
    labels = {"dockerai.managed": "1", "dockerai.kind": "subagent",
              "dockerai.task-id": label_value(task_id), "dockerai.sandbox-id": sandbox_id,
              "dockerai.agent": label_value(agent)}
    return [arg for k, v in labels.items() for arg in ("--label", f"{k}={v}")]


def build_child_scope(image: str, task_id: str, agent: str, sandbox_id: str) -> ChildScope:
    """Allowlisted parent limits plus the forced, non-negotiable keys. Nothing here comes from the model or the task."""
    scope = ChildScope({k: v for k, v in _base_policy().items() if k in _INHERITED_KEYS})
    # --pull=never: the image must already be local (digest-pinned), never fetched implicitly by `docker run`.
    extra_args = ["--read-only", "--pull=never", *run_labels(task_id, agent, sandbox_id)]
    scope.update({
        "TERMINAL_ENV": "docker",
        "TERMINAL_DOCKER_IMAGE": image,
        "TERMINAL_DOCKER_NETWORK": "false",
        "TERMINAL_CONTAINER_PERSISTENT": "false",
        "TERMINAL_DOCKER_PERSIST_ACROSS_PROCESSES": "false",
        "TERMINAL_DOCKER_SHARED_CONTAINER_KEY": "",
        "TERMINAL_DOCKER_ORPHAN_REAPER": "false",
        "TERMINAL_DOCKER_FORWARD_ENV": "[]",
        "TERMINAL_DOCKER_ENV": "{}",
        "TERMINAL_DOCKER_VOLUMES": "[]",
        "TERMINAL_DOCKER_MOUNT_CWD_TO_WORKSPACE": "false",
        "TERMINAL_DOCKER_RUN_AS_HOST_USER": "false",
        # true would drop --init and no-new-privileges (docker.py _build_security_args).
        "TERMINAL_DOCKER_SNAP_COMPAT": "false",
        "TERMINAL_DOCKER_EXTRA_ARGS": json.dumps(extra_args),
        "TERMINAL_CWD": SANDBOX_CWD,
    })
    return scope


def routed_profile_home(child: Any) -> Optional[Any]:
    """The child's profile route when it differs from the running profile (``delegated_profile_scope`` would
    then install that profile's own terminal policy over ours), else None."""
    from hermes_constants import get_hermes_home, hermes_home_key

    home = getattr(child, "_delegate_profile_home", None)
    if isinstance(home, (str, Path)) and hermes_home_key(home) != hermes_home_key(get_hermes_home()):
        return home
    return None
