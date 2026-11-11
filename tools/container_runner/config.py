"""F-001: reads and validates ``delegation.container_runner`` (flag and, for the prototype, the image)."""

from __future__ import annotations

import re
from typing import Optional

# Image reference pinned by digest: nothing mutable (tags) can reach `docker run`.
_DIGEST_IMAGE_RE = re.compile(r"^[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}$")


class ContainerRunnerError(RuntimeError):
    """The runner cannot give the task an isolated container; the task must fail (never fall back)."""


def _section() -> dict:
    from tools.delegate_tool_config import _cfg

    section = _cfg().get("container_runner")
    return section if isinstance(section, dict) else {}


def is_enabled() -> bool:
    """Flag ``delegation.container_runner.enabled`` (absent means off)."""
    from utils import is_truthy_value

    return is_truthy_value(_section().get("enabled"), default=False)


def validated_image() -> str:
    """The configured image; anything but ``name@sha256:<64 hex>`` fails closed."""
    image = _section().get("image")
    if not isinstance(image, str) or not image.strip():
        raise ContainerRunnerError("delegation.container_runner.image is required when the runner is enabled")
    image = image.strip()
    if not _DIGEST_IMAGE_RE.match(image):
        raise ContainerRunnerError(
            f"delegation.container_runner.image must be pinned by digest (name@sha256:<64 hex>), got {image!r}")
    return image


def label_value(value: Optional[str]) -> str:
    """Docker-label-safe form (same rule as the docker backend: [A-Za-z0-9_.-], at most 63 chars)."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", value or "")[:63] or "unknown"
