"""Thin wrapper over the Docker CLI for the runner (F-001).

The CLI process gets a minimal environment: it needs to find the daemon, not the agent's secrets.
"""

from __future__ import annotations

import os
import subprocess
from typing import Callable, Sequence

from tools.environments.docker import find_docker

_ENV_KEYS = ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "XDG_RUNTIME_DIR")


class DockerUnavailable(RuntimeError):
    """No docker CLI was found."""


def docker_env() -> dict[str, str]:
    return {key: os.environ[key] for key in _ENV_KEYS if key in os.environ}


def run_docker(args: Sequence[str], *, timeout: float = 60,
               runner: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> subprocess.CompletedProcess:
    """Run ``docker <args>`` and return the result without raising on a non-zero exit."""
    binary = find_docker()
    if not binary:
        raise DockerUnavailable("docker CLI not found")
    return runner([binary, *args], capture_output=True, text=True, timeout=timeout,
                  env=docker_env(), check=False)
