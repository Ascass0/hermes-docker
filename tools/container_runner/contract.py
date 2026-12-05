"""Transitional container contract until F-002 replaces it (F-001)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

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
    return Contract(
        image=image,
        cpus=cpus,
        memory=memory,
        pids_limit=cfg["pids_limit"],
        timeout_seconds=cfg["timeout_seconds"],
    )
