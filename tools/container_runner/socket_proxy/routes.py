"""Engine API path schema shared by the socket proxy modules (F-001 AC-14; ADR-005 decision 4).

One source for the version prefix, the 64-hex IDs and the exec routes, so the parser, the policy,
the ownership lookups and the server can never disagree on which path is which.
"""

from __future__ import annotations

import re

MAX_BODY_BYTES = 64 * 1024
# Safety ceiling, not a capacity setting: the proxy denies a create once this many ``container-runner.managed=1``
# containers exist, so a client that bypasses the runner's CapacityProvider cannot exhaust the host.
# Concurrent creates may each see room, so the ceiling can be exceeded by the in-flight creates.
MAX_MANAGED_CONTAINERS = 64

# API versions the supported Docker CLI negotiates (CLI 29.x sends /v1.54); anything else is denied.
API_VERSION = r"/v1\.(?:4[0-9]|[5-9][0-9])"
VERSION_RE = re.compile(API_VERSION + r"(?=/)")
# Any version-looking prefix: if it is not ``VERSION_RE`` the version is unsupported.
VERSION_LIKE_RE = re.compile(r"/v[0-9]")
HEX64 = r"[0-9a-f]{64}"
HEX64_RE = re.compile(HEX64)


def exec_path(operation: str) -> str:
    """Pattern of ``/exec/<id>/<operation>`` without version prefix; the ID is the group ``id``."""
    return rf"/exec/(?P<id>{HEX64})/{operation}"


EXEC_START_RE = re.compile(f"(?:{API_VERSION})?" + exec_path("start"))
CREATE_RE = re.compile(f"(?:{API_VERSION})?/containers/create")
WAIT_RE = re.compile(f"(?:{API_VERSION})?/containers/[^/]+/wait")
# Exec routes whose instance must belong to a managed container (checked by the server).
_EXEC_OWNED_RE = re.compile(f"(?:{API_VERSION})?" + exec_path("(?:start|json)"))


def owned_exec_id(path: str) -> str | None:
    """ID of the exec instance a request path addresses, or None if the path is not an exec route."""
    match = _EXEC_OWNED_RE.fullmatch(path)
    return match["id"] if match else None


__all__ = ["API_VERSION", "CREATE_RE", "EXEC_START_RE", "HEX64", "HEX64_RE", "MAX_BODY_BYTES",
           "MAX_MANAGED_CONTAINERS", "VERSION_LIKE_RE", "VERSION_RE", "WAIT_RE", "exec_path", "owned_exec_id"]
