"""Sandboxes alive in this process (F-001): the reaper never touches them."""

from __future__ import annotations

import threading

_lock = threading.Lock()
_active: set[str] = set()


def register(sandbox_id: str) -> None:
    with _lock:
        _active.add(sandbox_id)


def unregister(sandbox_id: str) -> None:
    with _lock:
        _active.discard(sandbox_id)


def active_ids() -> frozenset[str]:
    with _lock:
        return frozenset(_active)
