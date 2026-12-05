"""Transitional container contract until F-002 replaces it (F-001)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

_DIGEST_RE = re.compile(r"^\S+@sha256:[0-9a-f]{64}$")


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
    mounts: tuple = ()
    engine: str = "local"
    runtime: str = "default"


def contract_from_config(cfg: Mapping[str, Any]) -> Contract:
    """Build a contract from runner config; FM-01: the image must be pinned by digest, never pulled implicitly."""
    image = cfg.get("image")
    if not isinstance(image, str) or not image:
        raise ContractError("delegation.container_runner.image is required")
    if not _DIGEST_RE.match(image):
        raise ContractError("delegation.container_runner.image must be pinned as <name>@sha256:<64 hex>")
    return Contract(
        image=image,
        cpus=cfg["cpus"],
        memory=cfg["memory"],
        pids_limit=cfg["pids_limit"],
        timeout_seconds=cfg["timeout_seconds"],
    )
