"""Capacity permits (F-007 provides the real limits; F-001 always grants)."""

from __future__ import annotations

from typing import Any, Protocol


class CapacityProvider(Protocol):
    """Grants an opaque permit per sandbox; a refusal raises and the task fails closed."""

    def acquire(self, agent: str, engine: str, weight: int = 1) -> Any:
        """Return a permit for one sandbox of ``weight`` on ``engine``, or raise when there is no capacity."""
        ...

    def release(self, permit: Any) -> None:
        """Give the permit back; the lifecycle calls it exactly once per acquired permit."""
        ...


class AlwaysGrant:
    """F-001 provider: never limits capacity."""

    def acquire(self, agent: str, engine: str, weight: int = 1) -> tuple[str, str, int]:
        """Return the request itself as the permit."""
        return (agent, engine, weight)

    def release(self, permit: Any) -> None:
        """Nothing to give back."""
