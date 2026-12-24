"""Checks the real container against the contract with ``docker inspect`` (F-001 AC-02, AC-08; ADR-004 decision 3).

Defense in depth behind ``check_run_args``: every discrepancy is collected and the caller fails closed.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

from tools.container_runner.contract import MEMORY_RE, Contract
from tools.container_runner.docker_args import NAME_PREFIX, WORKDIR
from tools.container_runner.labels import PREFIX

TMPFS_TARGETS = frozenset({"/tmp", WORKDIR})
DOCKER_SOCKET = "docker.sock"
_NO_NEW_PRIVILEGES = {"no-new-privileges", "no-new-privileges:true"}
_SHARED_NAMESPACES = ("PidMode", "IpcMode", "UTSMode", "UsernsMode")
_MEMORY_UNITS = {"b": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3, "t": 1024 ** 4, "p": 1024 ** 5}


class VerificationError(RuntimeError):
    """The inspected container does not meet the contract; ``problems`` lists every discrepancy."""

    def __init__(self, problems: list[str]):
        super().__init__("container verification failed: " + "; ".join(problems))
        self.problems = problems


def memory_bytes(value: str) -> int:
    """Docker's ``--memory`` units (binary multiples); raises ``ValueError`` if unparseable."""
    match = MEMORY_RE.fullmatch(str(value).strip())
    if not match:
        raise ValueError(f"unparseable memory value: {value!r}")
    unit = (match[2] or "b").lower()
    return int(Decimal(match[1]) * _MEMORY_UNITS[unit])


def nano_cpus(value: Any) -> int:
    """CPU count (or fraction) as the nano-CPUs ``docker inspect`` reports; raises ``ValueError`` if unreadable."""
    try:
        return int(Decimal(str(value)) * 1_000_000_000)
    except InvalidOperation as exc:
        raise ValueError(f"unparseable cpus value: {value!r}") from exc


def verify_container(inspect: Mapping[str, Any], *, contract: Contract, labels: Mapping[str, str],
                     sandbox_id: str, uid: int, gid: int, image_env: Sequence[str]) -> None:
    """Raise ``VerificationError`` unless ``inspect`` (one ``docker inspect`` object) matches the contract.

    ``image_env`` is the image's own ``Config.Env``: the runner adds no variable, so the container must have no other.
    Image labels are merged into ``Config.Labels`` by Docker, so only the ``container-runner.*`` ones are compared.
    """
    config = inspect.get("Config") or {}
    host = inspect.get("HostConfig") or {}
    problems: list[str] = []

    def expect(ok: bool, message: str) -> None:
        if not ok:
            problems.append(message)

    expect(inspect.get("Name") == f"/{NAME_PREFIX}{sandbox_id}", "container name does not match the sandbox id")
    expect(config.get("Image") == contract.image, "image is not the contract image pinned by digest")
    found = {k: v for k, v in (config.get("Labels") or {}).items() if k.startswith(PREFIX)}
    expect(found == dict(labels), f"{PREFIX}* labels are not exactly the lifecycle labels")
    expect(config.get("User") == f"{uid}:{gid}", f"user is not {uid}:{gid}")
    expect(host.get("CapDrop") == ["ALL"], "CapDrop is not [ALL]")
    expect(not host.get("CapAdd"), "CapAdd must be empty")
    security = host.get("SecurityOpt") or []
    expect(len(security) == 1 and security[0] in _NO_NEW_PRIVILEGES, "SecurityOpt must be exactly no-new-privileges")
    expect(host.get("ReadonlyRootfs") is True, "root filesystem is not read-only")
    expect(host.get("NetworkMode") == contract.network, f"NetworkMode is not {contract.network}")
    expect(host.get("PidsLimit") == contract.pids_limit, f"PidsLimit is not {contract.pids_limit}")
    expect(host.get("Init") is True, "init is not PID 1")
    expect(host.get("Privileged") is False, "container is privileged")
    for key in _SHARED_NAMESPACES:
        mode = str(host.get(key) or "")
        expect(mode != "host" and not mode.startswith("container:"), f"{key} shares a namespace")
    if contract.runtime != "default":
        expect(host.get("Runtime") == contract.runtime, f"runtime is not {contract.runtime}")
    _check_limits(host, contract, expect)
    _check_mounts(inspect, host, expect)
    _check_env(config.get("Env") or [], image_env, expect)
    if problems:
        raise VerificationError(problems)


def _check_limits(host: Mapping[str, Any], contract: Contract, expect) -> None:
    try:
        expect(host.get("Memory") == memory_bytes(contract.memory), f"Memory is not {contract.memory}")
        expect(host.get("NanoCpus") == nano_cpus(contract.cpus), f"NanoCpus is not {contract.cpus} CPUs")
    except ValueError as exc:
        expect(False, str(exc))


def _check_mounts(inspect: Mapping[str, Any], host: Mapping[str, Any], expect) -> None:
    binds = host.get("Binds") or []
    host_mounts = host.get("Mounts") or []
    mounts = inspect.get("Mounts") or []
    expect(not binds, "bind mounts are not allowed")
    expect(not host_mounts, "mounts are not allowed")
    expect(not host.get("Devices"), "devices are not allowed")
    expect(all(m.get("Type") == "tmpfs" and m.get("Destination") in TMPFS_TARGETS for m in mounts),
           "only the /tmp and /work tmpfs may be mounted")
    tmpfs = host.get("Tmpfs") or {}
    expect(set(tmpfs) == TMPFS_TARGETS and all("size=" in str(opts) for opts in tmpfs.values()),
           "tmpfs must be exactly /tmp and /work with a size limit")
    expect(DOCKER_SOCKET not in repr((binds, host_mounts, mounts)), "the Docker socket must never be mounted")


def _check_env(env: Sequence[str], image_env: Sequence[str], expect) -> None:
    allowed = {str(entry).partition("=")[0] for entry in image_env}
    extra = sorted({str(entry).partition("=")[0] for entry in env} - allowed)
    expect(not extra, f"environment has variables the image does not declare: {extra}")
