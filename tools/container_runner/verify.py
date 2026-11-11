"""F-001: post-creation checks that fail closed.

Upstream's docker backend silently drops some hardening (cgroup probe failure omits ``--pids-limit``; snap compat
omits ``--init``; ``_readonly_skill_mount_args`` binds credential files; the egress proxy injects ``-e`` tokens).
Instead of trusting the argv, the container that actually exists is inspected.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from tools.container_runner.config import ContainerRunnerError

# docker CLI runner: argv (without the docker executable) -> CompletedProcess
DockerRun = Callable[[list[str]], Any]

# F-001: allowlists (fail closed). Values observed in the real container created by the upstream backend.
# CapAdd = _BASE_SECURITY_ARGS + _PRIVDROP_CAP_ARGS in tools/environments/docker.py (hardcoded on purpose:
# a capability upstream adds later must be reviewed, not inherited).
_ALLOWED_CAP_ADD = frozenset({"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETUID", "SETGID"})
_ALLOWED_NAMESPACE_MODES = frozenset({"", "private", "none"})  # PidMode/IpcMode; never host or container:<id>
# Variables the upstream backend injects with forward_env=[] and docker_env={}: none (HOME/PATH/TERM come from
# the image or from `docker exec`).
_ALLOWED_INJECTED_ENV: frozenset[str] = frozenset()


def credential_host_paths() -> set[str]:
    """Host paths of the credential files registered in the current context (skills or terminal.credential_files)."""
    import tools.credential_files as cf

    return {str(entry["host_path"]) for entry in cf.get_credential_file_mounts()}


def require_no_credential_mounts() -> None:
    """upstream DockerEnvironment always adds ``_readonly_skill_mount_args()`` and no TERMINAL_* key switches it
    off, so a registered credential file would be bind-mounted into the sandbox: refuse before creating anything."""
    paths = sorted(credential_host_paths())
    if paths:
        raise ContainerRunnerError(
            f"{len(paths)} credential file(s) are registered for this task (skills / terminal.credential_files); "
            "the docker backend would mount them into the sandbox, so the container runner refuses to start")


def require_no_env_passthrough() -> None:
    """DockerEnvironment injects ``-e`` for skill-registered and ``terminal.env_passthrough`` names on every exec
    (``_profile_scoped_passthrough``), invisible to ``Config.Env``: refuse while any is registered."""
    from tools.env_passthrough import get_all_passthrough

    names = sorted(get_all_passthrough())
    if names:
        raise ContainerRunnerError(
            f"{len(names)} environment passthrough name(s) are registered (skills / terminal.env_passthrough); "
            "the docker backend would inject them into the sandbox, so the container runner refuses to start")


def require_no_egress_proxy() -> None:
    """With ``proxy.enabled`` upstream injects proxy tokens as ``-e`` plus a CA bind mount, regardless of the network."""
    from hermes_cli.config import load_config

    try:
        enabled = bool((load_config().get("proxy") or {}).get("enabled"))
    except Exception as exc:  # boundary: an unreadable config must not silently pass
        raise ContainerRunnerError(f"cannot read proxy configuration, refusing to start a sandbox: {exc}") from exc
    if enabled:
        raise ContainerRunnerError("proxy.enabled injects egress-proxy tokens into the container; "
                                   "the container runner refuses to start with it")


def _inspect(run: DockerRun, argv: list[str], what: str) -> Any:
    result = run(argv)
    if result.returncode != 0:
        raise ContainerRunnerError(f"docker inspect of {what} failed: {result.stderr.strip()[:300]}")
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise ContainerRunnerError(f"docker inspect of {what} returned invalid JSON") from exc


def find_container(run: DockerRun, sandbox_id: str) -> str:
    """Id of the single container labeled ``dockerai.managed=1`` + this sandbox's id."""
    result = run(["ps", "-a", "-q", "--filter", "label=dockerai.managed=1",
                  "--filter", f"label=dockerai.sandbox-id={sandbox_id}"])
    ids = result.stdout.split()
    if result.returncode != 0 or len(ids) != 1:
        raise ContainerRunnerError(f"expected exactly one container for sandbox {sandbox_id}, found {len(ids)}")
    return ids[0]


def verify_sandbox(run: DockerRun, sandbox_id: str, image: str) -> None:
    """Raise ``ContainerRunnerError`` unless the live container meets the whole hardening contract."""
    cid = find_container(run, sandbox_id)
    [info] = _inspect(run, ["inspect", cid], f"container {cid[:12]}")
    problems = _hardening_problems(info, image) + _mount_problems(info) + _env_problems(run, info)
    if problems:
        raise ContainerRunnerError(f"sandbox container {cid[:12]} is not hardened: " + "; ".join(problems))


def _norm_cap(cap: str) -> str:
    cap = str(cap).upper()
    return cap[4:] if cap.startswith("CAP_") else cap


def _hardening_problems(info: dict, image: str) -> list[str]:
    host = info.get("HostConfig") or {}
    extra_caps = sorted({_norm_cap(c) for c in host.get("CapAdd") or []} - _ALLOWED_CAP_ADD)
    checks = (
        ("CapDrop does not contain ALL", "ALL" in [c.upper() for c in host.get("CapDrop") or []]),
        (f"CapAdd outside the allowlist: {extra_caps}", not extra_caps),
        ("container is privileged", host.get("Privileged") is False),
        ("no-new-privileges missing", any("no-new-privileges" in o for o in host.get("SecurityOpt") or [])),
        ("PidsLimit not set", isinstance(host.get("PidsLimit"), int) and host["PidsLimit"] > 0),
        ("NetworkMode is not none", host.get("NetworkMode") == "none"),
        ("root filesystem is not read-only", host.get("ReadonlyRootfs") is True),
        ("init is not PID 1", host.get("Init") is True),
        (f"PidMode {host.get('PidMode')!r} is not allowed", (host.get("PidMode") or "") in _ALLOWED_NAMESPACE_MODES),
        (f"IpcMode {host.get('IpcMode')!r} is not allowed", (host.get("IpcMode") or "") in _ALLOWED_NAMESPACE_MODES),
        ("UsernsMode is set", not host.get("UsernsMode")),
        ("host devices are exposed", not host.get("Devices")),
        ("a security profile is unconfined", not any("unconfined" in o for o in host.get("SecurityOpt") or [])),
        ("sysctls are set", not host.get("Sysctls")),
        (f"image is not {image}", (info.get("Config") or {}).get("Image") == image),
    )
    return [msg for msg, ok in checks if not ok]


def _allowed_ro_binds() -> set[tuple[str, str]]:
    """(host source, container path) pairs of the directory mounts ``_readonly_skill_mount_args`` adds."""
    import tools.credential_files as cf

    return {(str(Path(e["host_path"]).resolve()), str(e["container_path"]))
            for e in (*cf.get_skills_directory_mount(), *cf.get_cache_directory_mounts())}


def _mount_problems(info: dict) -> list[str]:
    """Allowlist: tmpfs, and read-only directory binds under HERMES_HOME that are exactly upstream's skills/cache mounts."""
    from hermes_constants import get_hermes_home

    credentials = credential_host_paths()
    home = get_hermes_home().resolve()
    allowed = _allowed_ro_binds()
    problems = []
    for mount in info.get("Mounts") or []:
        kind, source, dest = mount.get("Type"), str(mount.get("Source", "")), mount.get("Destination")
        if kind == "tmpfs":
            continue
        what = f"{kind} mount {source} -> {dest}"
        if kind != "bind":
            problems.append(what)
        elif mount.get("RW") is not False:
            problems.append(f"writable {what}")
        elif "docker.sock" in source:
            problems.append(f"docker socket {what}")
        elif source in credentials or Path(source).is_file():
            problems.append(f"file bind mount {source} -> {dest}")
        elif not Path(source).resolve().is_relative_to(home):
            problems.append(f"bind outside HERMES_HOME: {source} -> {dest}")
        elif (str(Path(source).resolve()), dest) not in allowed:
            problems.append(f"bind not among upstream's skills/cache mounts {source} -> {dest}")
    return problems


def _env_problems(run: DockerRun, info: dict) -> list[str]:
    """Variables the container has beyond its image's own must be on the (empty) upstream allowlist."""
    config = info.get("Config") or {}
    image_info = _inspect(run, ["image", "inspect", config.get("Image", "")], "image")
    inherited = set(((image_info[0].get("Config") or {}).get("Env")) or [])
    injected = [e for e in config.get("Env") or [] if e not in inherited]
    return [f"injected env {e.partition('=')[0]}" for e in injected
            if e.partition("=")[0] not in _ALLOWED_INJECTED_ENV]


def close_env_passthrough(env: Any) -> None:
    """Pin an empty passthrough resolver on the child's *instance* so no later ``exec`` injects variables, even
    if a skill registers some mid-task (the registry is a process-global set). Fails closed if *env* is not a
    DockerEnvironment."""
    from tools.environments.docker import DockerEnvironment

    if not isinstance(env, DockerEnvironment):
        raise ContainerRunnerError(f"sandbox environment is {type(env).__name__}, not a DockerEnvironment")
    # F-001: couples to the upstream internal DockerEnvironment._resolve_passthrough_env; full F-001
    # (alternative B of the report) must replace this.
    env._resolve_passthrough_env = lambda: ({}, set())
    if "-e" in env._build_init_env_args():  # also refreshes _init_env_values / _init_unset_passthrough_names
        raise ContainerRunnerError("sandbox environment still forwards variables after closing passthrough")
    env._init_env_args = []
