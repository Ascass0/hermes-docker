"""Capacity permits (F-007 provides the real limits; F-001 always grants)."""

from __future__ import annotations

from typing import Any, Protocol


class CapacityProvider(Protocol):
    def acquire(self, agent: str, engine: str, weight: int = 1) -> Any: ...

    def release(self, permit: Any) -> None: ...


class AlwaysGrant:
    def acquire(self, agent: str, engine: str, weight: int = 1) -> tuple[str, str, int]:
        return (agent, engine, weight)

    def release(self, permit: Any) -> None:
        return None
