"""Transitional container contract until F-002 replaces it (F-001)."""

from __future__ import annotations

import os
import posixpath
import re
from dataclasses import dataclass
from typing import Any, Mapping

from tools.container_runner.labels import RUNNER_NAME

DIGEST_RE = re.compile(r"\S+@sha256:[0-9a-f]{64}")
MEMORY_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)([bkmgtp])?b?", re.IGNORECASE)


class ContractError(ValueError):
    """The runner configuration cannot produce a safe contract."""


@dataclass(frozen=True)
class Contract:
    image: str
    cpus: float
    memory: str
    pids_limit: int
    timeout_seconds: int
    network: str = "none"
    engine: str = "local"
    runtime: str = "default"
    # None only for tests that inject ``run``: the default Docker runner refuses it (FM-06).
    docker_host: str | None = None


_HOST_KEY = "delegation.container_runner.docker_host"


def validate_docker_host(value: Any) -> str:
    """The proxy endpoint: ``unix://<absolute path>``, never the daemon's own socket (ADR-005 decision 1; FM-06).

    The path is also resolved (non-strict ``realpath``), so a symlink to the daemon socket is rejected.
    Detecting the daemon socket is a heuristic on the name and the resolved path: a daemon socket with
    another name is not detected. The real barrier is the reference deployment, where only the proxy
    container mounts the daemon socket (ADR-005 decisions 5 and 6).
    """
    if not isinstance(value, str) or not value:
        raise ContractError(f"{_HOST_KEY} is required: set it to the proxy socket, "
                            f"e.g. unix:///run/{RUNNER_NAME}/proxy.sock")
    if not value.startswith("unix://"):
        raise ContractError(f"{_HOST_KEY} must be a unix:// socket (tcp, ssh, npipe and fd are not accepted), "
                            f"got {value!r}")
    path = value[len("unix://"):]
    if not path.startswith("/"):
        raise ContractError(f"{_HOST_KEY} must be unix://<absolute path>, got {value!r}")
    if ".." in path.split("/"):
        raise ContractError(f"{_HOST_KEY} must not contain '..', got {value!r}")
    if any("docker.sock" in candidate for candidate in (posixpath.normpath(path), os.path.realpath(path))):
        raise ContractError(f"{_HOST_KEY} points at the Docker daemon socket; "
                            "use the runner proxy socket instead")
    return value


def contract_from_config(cfg: Mapping[str, Any]) -> Contract:
    """Build a contract from runner config; FM-01: the image must be pinned by digest, never pulled implicitly."""
    image = cfg.get("image")
    if not isinstance(image, str) or not image:
        raise ContractError("delegation.container_runner.image is required")
    if not DIGEST_RE.fullmatch(image):
        raise ContractError("delegation.container_runner.image must be pinned as <name>@sha256:<64 hex>")
    cpus, memory = cfg["cpus"], cfg["memory"]
    if isinstance(cpus, bool) or not isinstance(cpus, (int, float)) or not cpus > 0:
        raise ContractError("delegation.container_runner.cpus must be a number greater than 0")
    if not isinstance(memory, str) or not MEMORY_RE.fullmatch(memory):
        raise ContractError("delegation.container_runner.memory must look like 512m or 1g")
    for key in ("pids_limit", "timeout_seconds"):
        value = cfg[key]
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ContractError(f"delegation.container_runner.{key} must be an integer greater than 0")
    docker_host = validate_docker_host(cfg.get("docker_host"))
    return Contract(
        image=image,
        cpus=cpus,
        memory=memory,
        pids_limit=cfg["pids_limit"],
        timeout_seconds=cfg["timeout_seconds"],
        docker_host=docker_host,
    )
