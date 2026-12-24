"""Lifecycle labels of runner containers (F-001, "Etiquetas de ciclo de vida")."""

from __future__ import annotations

import re
import uuid

# Technical prefix of every runner identifier (ADR-006 decision 9).
RUNNER_NAME = "container-runner"
PREFIX = f"{RUNNER_NAME}."
MANAGED = f"{PREFIX}managed"
KIND = f"{PREFIX}kind"
AGENT = f"{PREFIX}agent"
SUBAGENT = f"{PREFIX}subagent"
TASK_ID = f"{PREFIX}task-id"
SANDBOX_ID = f"{PREFIX}sandbox-id"
ENGINE = f"{PREFIX}engine"
RUNTIME = f"{PREFIX}runtime"

REQUIRED_LABELS = (MANAGED, KIND, AGENT, SUBAGENT, TASK_ID, SANDBOX_ID, ENGINE, RUNTIME)

_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")
_SANDBOX_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_MAX_VALUE = 63


class LabelError(ValueError):
    """A label value cannot be made safe."""


def new_sandbox_id() -> str:
    return uuid.uuid4().hex


def sanitize_label_value(value: str) -> str:
    """Replace unsafe characters and bound the length; empty results are rejected."""
    cleaned = _UNSAFE.sub("_", str(value))[:_MAX_VALUE]
    if not cleaned:
        raise LabelError("label value is empty")
    return cleaned


def build_labels(*, agent: str, subagent: str, task_id: str, sandbox_id: str,
                 engine: str, runtime: str) -> dict[str, str]:
    """Sanitized labels; ``sandbox-id`` must be unique because sanitized task IDs can collide."""
    if not _SANDBOX_ID_RE.match(sandbox_id):
        raise LabelError("sandbox_id must be 32 lowercase hex characters")
    return {
        MANAGED: "1",
        KIND: "subagent",
        AGENT: sanitize_label_value(agent),
        SUBAGENT: sanitize_label_value(subagent),
        TASK_ID: sanitize_label_value(task_id),
        SANDBOX_ID: sandbox_id,
        ENGINE: sanitize_label_value(engine),
        RUNTIME: sanitize_label_value(runtime),
    }
