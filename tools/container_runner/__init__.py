"""F-001: ephemeral per-task container runner for delegated subagents (validation prototype).

Upstream touches only ``prepare`` and ``release``; both are inert unless
``delegation.container_runner.enabled`` is true. Spec: fork/docs/02-cambios-sobre-upstream.md#f-001.
"""

from tools.container_runner.lifecycle import prepare, release

__all__ = ["prepare", "release"]
