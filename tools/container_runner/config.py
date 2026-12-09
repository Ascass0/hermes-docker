"""Reads ``delegation.container_runner.*`` (F-001, "Primera entrega")."""

from __future__ import annotations

from typing import Any

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "image": None,
    "docker_host": None,
    "cpus": 1,
    "memory": "1g",
    "pids_limit": 256,
    "timeout_seconds": 600,
}


class ConfigError(ValueError):
    """``delegation.container_runner`` holds a value the runner cannot honour (fail closed)."""


def load_runner_config() -> dict[str, Any]:
    """Runner settings with defaults applied; same config source as the delegation tool."""
    from tools.delegate_tool_config import _load_config

    section = _load_config().get("container_runner")
    configured = section if isinstance(section, dict) else {}
    return {**DEFAULTS, **{k: v for k, v in configured.items() if k in DEFAULTS}}


def is_enabled() -> bool:
    """The flag; a non-boolean value is an error, never a silent fallback to no isolation."""
    enabled = load_runner_config()["enabled"]
    if not isinstance(enabled, bool):
        raise ConfigError(f"delegation.container_runner.enabled must be true or false, got {enabled!r}")
    return enabled
