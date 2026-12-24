"""Allow-list policy of the Docker socket proxy (F-001 AC-14; ADR-005 decisions 3 and 4).

Pure function: request line and body in, ``Decision`` out. The only lookup it needs, whether a
container is managed, is injected by the caller. Anything not recognised is denied, and denial
reasons never echo request content.

The ``MAX_*`` constants are safety ceilings of the proxy, not the contract: the runner's own limits
are lower (``config.py``); the ceilings only stop a client that bypasses the runner from voiding the
PIDs, memory and CPU limits with huge values.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.parse import parse_qsl

from tools.container_runner.contract import DIGEST_RE
from tools.container_runner.docker_args import NAME_PREFIX, RunArgsError, check_run_args
from tools.container_runner.labels import MANAGED, REQUIRED_LABELS, SANDBOX_ID
from tools.container_runner.socket_proxy.routes import (HEX64, MAX_BODY_BYTES, VERSION_LIKE_RE, VERSION_RE,
                                                        exec_path)
from tools.container_runner.verify import TMPFS_TARGETS

MAX_PIDS_LIMIT = 4096
MAX_MEMORY_BYTES = 16 * 1024**3
MAX_NANO_CPUS = 16 * 10**9

_SAFE_PATH_RE = re.compile(r"/[A-Za-z0-9._@:/-]+")
_SAFE_QUERY_RE = re.compile(r"[A-Za-z0-9._~%=&-]*")
_CONTAINER_RE = re.compile(HEX64 + "|" + re.escape(NAME_PREFIX) + r"[0-9a-f]{32}")
_MANAGED_FILTER = f"{MANAGED}=1"

# Keys the Docker CLI sends in ``containers/create`` (captured from CLI 29.3.1, API 1.54) whose only
# accepted value is the CLI default; ``null`` is always accepted because the daemon reads it as the default.
_CONFIG_FIXED: dict[str, tuple[Any, ...]] = {
    "Hostname": ("",), "Domainname": ("",), "AttachStdin": (False,), "AttachStdout": (False,),
    "AttachStderr": (False,), "Tty": (False,), "OpenStdin": (False,), "StdinOnce": (False,),
    "Env": ([],), "Volumes": ({},), "Entrypoint": (),
    "NetworkingConfig": ({}, {"EndpointsConfig": {}}),
}
_EMPTY_LISTS = ("Binds", "VolumesFrom", "CapAdd", "Dns", "DnsOptions", "DnsSearch", "ExtraHosts",
                "GroupAdd", "Links", "BlkioWeightDevice", "BlkioDeviceReadBps", "BlkioDeviceWriteBps",
                "BlkioDeviceReadIOps", "BlkioDeviceWriteIOps", "Devices", "DeviceCgroupRules",
                "DeviceRequests", "Ulimits", "Mounts")
_EMPTY_STRINGS = ("ContainerIDFile", "VolumeDriver", "CgroupnsMode", "IpcMode", "Cgroup", "PidMode",
                  "UTSMode", "UsernsMode", "Isolation", "CgroupParent", "CpusetCpus", "CpusetMems")
_ZEROS = ("OomScoreAdj", "ShmSize", "CpuShares", "BlkioWeight", "CpuPeriod", "CpuQuota",
          "CpuRealtimePeriod", "CpuRealtimeRuntime", "MemoryReservation", "MemorySwap", "CpuCount",
          "CpuPercent", "IOMaximumIOps", "IOMaximumBandwidth")
_HOST_FIXED: dict[str, tuple[Any, ...]] = {
    **{key: ([],) for key in _EMPTY_LISTS},
    **{key: ("",) for key in _EMPTY_STRINGS},
    **{key: (0,) for key in _ZEROS},
    "LogConfig": ({"Type": "", "Config": {}},),
    "PortBindings": ({},),
    "RestartPolicy": ({"Name": "no", "MaximumRetryCount": 0}, {"Name": "", "MaximumRetryCount": 0}),
    "AutoRemove": (False,), "ConsoleSize": ([0, 0],), "Privileged": (False,),
    "PublishAllPorts": (False,), "OomKillDisable": (False,), "MemorySwappiness": (-1,),
    "MaskedPaths": (), "ReadonlyPaths": (),
}
# Keys rebuilt into a ``docker run`` vector and checked by ``check_run_args`` (same rules as the runner).
_CONFIG_VECTOR = frozenset({"User", "Image", "Cmd", "WorkingDir", "Labels", "HostConfig"})
_HOST_VECTOR = frozenset({"NetworkMode", "CapDrop", "SecurityOpt", "ReadonlyRootfs", "Tmpfs",
                          "PidsLimit", "Memory", "NanoCpus", "Init"})
_REASONS = {
    "Privileged": "privileged containers are not allowed",
    "Binds": "bind mounts are not allowed", "Mounts": "mounts are not allowed",
    "VolumesFrom": "volumes from other containers are not allowed",
    "Devices": "devices are not allowed", "CapAdd": "added capabilities are not allowed",
    **{key: "host or shared namespaces are not allowed"
       for key in ("PidMode", "IpcMode", "UsernsMode", "UTSMode", "CgroupnsMode", "Cgroup")},
    "Env": "environment variables are not allowed", "Volumes": "anonymous volumes are not allowed",
    "Entrypoint": "entrypoint override is not allowed",
    "NetworkingConfig": "network endpoints are not allowed",
    "MaskedPaths": "masked paths must keep the default", "ReadonlyPaths": "read-only paths must keep the default",
}


@dataclass(frozen=True)
class Decision:
    """Outcome of the policy; ``reason`` is short and never contains request content."""

    allowed: bool
    reason: str


IsManaged = Callable[[str], bool]
# Common signature of the route handlers: path match, parsed query, body (b"" if none) and the
# ownership lookup. Not every handler needs every argument; the table keeps them uniform.
Handler = Callable[[re.Match[str], Mapping[str, str], bytes, IsManaged], Decision]
_LABEL_FORBIDDEN = ("=", "\n", "\r", "\x00")


class _Denied(Exception):
    """Internal: the request is denied for ``reason``."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def decide(method: str, target: str, body: bytes | None, *, is_managed: IsManaged) -> Decision:
    """Allow or deny one Engine API request; ``target`` is the raw request target (path and query).

    ``is_managed(ref)`` must return True only for containers labelled ``container-runner.managed=1``; the caller
    owns its I/O and must treat an exception from it as a denial.
    """
    try:
        if body is not None and len(body) > MAX_BODY_BYTES:
            raise _Denied("request body is too large")
        path, query = _split_target(target)
        for verb, pattern, handler in _ROUTES:
            match = pattern.fullmatch(path)
            if match and method == verb:
                return handler(match, query, body or b"", is_managed)
        raise _Denied("operation is not allowed")
    except _Denied as denied:
        return Decision(False, denied.reason)


def _split_target(target: str) -> tuple[str, dict[str, str]]:
    raw_path, _, raw_query = target.partition("?")
    version = VERSION_RE.match(raw_path)
    if not version and VERSION_LIKE_RE.match(raw_path):
        raise _Denied("API version is not supported")
    path = raw_path[version.end():] if version else raw_path
    if not _SAFE_PATH_RE.fullmatch(path) or ".." in path:
        raise _Denied("malformed path")
    if any(segment in ("", ".") for segment in path[1:].split("/")):
        raise _Denied("malformed path")
    if not _SAFE_QUERY_RE.fullmatch(raw_query):
        raise _Denied("malformed query")
    try:
        pairs = parse_qsl(raw_query, keep_blank_values=True, strict_parsing=bool(raw_query))
    except ValueError as exc:
        raise _Denied("malformed query") from exc
    query = dict(pairs)
    if len(query) != len(pairs):
        raise _Denied("duplicate query parameter")
    return path, query


def _exact_query(query: Mapping[str, str], expected: Mapping[str, str] | None = None) -> None:
    if dict(query) != dict(expected or {}):
        raise _Denied("query is not allowed")


def _no_body(body: bytes) -> None:
    if body:
        raise _Denied("request body is not allowed")


def _managed(ref: str, is_managed: IsManaged) -> None:
    if not is_managed(ref):
        raise _Denied("container is not managed")


def _json_object(body: bytes) -> dict[str, Any]:
    def no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise _Denied("duplicate JSON key")
        return result

    def no_constants(_: str) -> Any:
        raise _Denied("invalid JSON")

    try:
        value = json.loads(body.decode("utf-8"), object_pairs_hook=no_duplicates, parse_constant=no_constants)
    except (UnicodeDecodeError, ValueError) as exc:
        raise _Denied("invalid JSON") from exc
    if not isinstance(value, dict):
        raise _Denied("JSON body must be an object")
    return value


def _same(value: Any, expected: Any) -> bool:
    """Type-strict equality (``0`` is not ``False``)."""
    return json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True)


def _check_fixed(values: Mapping[str, Any], fixed: Mapping[str, tuple[Any, ...]], vector: frozenset[str],
                 scope: str) -> None:
    for key, value in values.items():
        if key in vector:
            continue
        if key not in fixed:
            raise _Denied(f"unknown {scope} key")
        if value is not None and not any(_same(value, allowed) for allowed in fixed[key]):
            raise _Denied(_REASONS.get(key, f"{scope}.{key} must keep its default"))


def _printable(value: Any) -> bool:
    return isinstance(value, str) and value.isprintable()


def _text(values: Mapping[str, Any], key: str) -> str:
    value = values.get(key)
    if not _printable(value):
        raise _Denied(f"{key} must be a printable string")
    return value


def _texts(values: Mapping[str, Any], key: str) -> list[str]:
    items = values.get(key)
    if not isinstance(items, list) or not all(_printable(item) for item in items):
        raise _Denied(f"{key} must be a list of strings")
    return items


def _text_map(values: Mapping[str, Any], key: str) -> dict[str, str]:
    items = values.get(key)
    if not isinstance(items, dict) or not all(_printable(k) and _printable(v) for k, v in items.items()):
        raise _Denied(f"{key} must map strings to strings")
    return items


def _bounded(values: Mapping[str, Any], key: str, ceiling: int) -> int:
    value = values.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _Denied(f"{key} must be a positive integer")
    if value > ceiling:
        raise _Denied(f"{key} exceeds the proxy ceiling")
    return value


def _run_vector(name: str, config: Mapping[str, Any], host: Mapping[str, Any]) -> list[str]:
    """Rebuild the ``docker run`` vector the body stands for, so ``check_run_args`` applies unchanged."""
    tmpfs = _text_map(host, "Tmpfs")
    if set(tmpfs) != TMPFS_TARGETS:
        raise _Denied("tmpfs must be exactly /tmp and /work")
    args = ["run", "-d", f"--name={name}", f"--user={_text(config, 'User')}"]
    args += ["--init"] if host.get("Init") is True else []
    args += ["--read-only"] if host.get("ReadonlyRootfs") is True else []
    args += [f"--cap-drop={value}" for value in _texts(host, "CapDrop")]
    args += [f"--security-opt={value}" for value in _texts(host, "SecurityOpt")]
    args += [f"--pids-limit={_bounded(host, 'PidsLimit', MAX_PIDS_LIMIT)}",
             f"--cpus={_bounded(host, 'NanoCpus', MAX_NANO_CPUS)}",
             f"--memory={_bounded(host, 'Memory', MAX_MEMORY_BYTES)}", f"--network={_text(host, 'NetworkMode')}",
             f"--workdir={_text(config, 'WorkingDir')}", "--pull=never"]
    args += [f"--tmpfs={target}:{options}" for target, options in tmpfs.items()]
    args += [f"--label={key}={value}" for key, value in _text_map(config, "Labels").items()]
    return args + [_text(config, "Image"), *_texts(config, "Cmd")]


def _create(match: re.Match[str], query: Mapping[str, str], body: bytes, is_managed: IsManaged) -> Decision:
    if set(query) != {"name"}:
        raise _Denied("create needs exactly the name parameter")
    config = _json_object(body)
    host = config.get("HostConfig")
    if not isinstance(host, dict):
        raise _Denied("HostConfig must be an object")
    _check_fixed(config, _CONFIG_FIXED, _CONFIG_VECTOR, "top-level")
    _check_fixed(host, _HOST_FIXED, _HOST_VECTOR, "HostConfig")
    # Only "none": "", "default" and "bridge" reach the default bridge, a name joins a user network.
    if host.get("NetworkMode") != "none":
        raise _Denied("network must be none")
    _check_create_labels(config)
    image = _text(config, "Image")
    # check_run_args would parse a leading "-" as an option and name it in its message (no body echo).
    if image.startswith("-") or not DIGEST_RE.fullmatch(image):
        raise _Denied("image must be pinned by digest")
    try:
        check_run_args(_run_vector(query["name"], config, host))
    except RunArgsError as exc:
        raise _Denied(f"create body rejected: {exc}") from exc
    if query["name"] != f"{NAME_PREFIX}{config['Labels'][SANDBOX_ID]}":
        raise _Denied("container name does not match the sandbox id label")
    return Decision(True, "create")


def _check_create_labels(config: Mapping[str, Any]) -> None:
    """Exact label set on the dict itself: a key such as ``container-runner.agent=x`` would read as another key
    once flattened into ``--label=k=v`` (F-001 AC-14)."""
    labels = _text_map(config, "Labels")
    if any(char in item for pair in labels.items() for item in pair for char in _LABEL_FORBIDDEN):
        raise _Denied("labels must not contain '=', line breaks or NUL")
    if set(labels) != set(REQUIRED_LABELS):
        raise _Denied("labels must be exactly the F-001 lifecycle set")


def _exec_create(match: re.Match[str], query: Mapping[str, str], body: bytes, is_managed: IsManaged) -> Decision:
    _exact_query(query)
    config = _json_object(body)
    for key, value in config.items():
        if key == "Cmd":
            continue
        if key not in _EXEC_CHECKS:
            raise _Denied("unknown exec key")
        if not _EXEC_CHECKS[key](value):
            raise _Denied(f"exec {key} is not allowed")
    if not _exec_command(config.get("Cmd")):
        raise _Denied("Cmd must be a list of strings")
    _managed(match["ref"], is_managed)
    return Decision(True, "exec create")


def _exec_command(value: Any) -> bool:
    """A non-empty list of strings; unlike create-time values, tool commands legitimately hold newlines."""
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and "\x00" not in v for v in value)


def _optional_bool(value: Any) -> bool:
    return value is None or isinstance(value, bool)


def _console_size(value: Any) -> bool:
    return value is None or (isinstance(value, list) and len(value) == 2
                             and all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in value))


_EXEC_CHECKS: dict[str, Callable[[Any], bool]] = {
    "User": lambda v: v in (None, ""), "Privileged": lambda v: v is None or v is False,
    "Env": lambda v: v is None or v == [], "WorkingDir": lambda v: v is None or isinstance(v, str),
    "DetachKeys": lambda v: v is None or isinstance(v, str), "ConsoleSize": _console_size,
    **{key: _optional_bool for key in ("Tty", "AttachStdin", "AttachStdout", "AttachStderr")},
}


def _exec_start(match: re.Match[str], query: Mapping[str, str], body: bytes, is_managed: IsManaged) -> Decision:
    _exact_query(query)
    config = _json_object(body)
    allowed = {"Detach": _optional_bool, "Tty": _optional_bool, "ConsoleSize": _console_size}
    if not set(config) <= set(allowed) or not all(allowed[key](value) for key, value in config.items()):
        raise _Denied("exec start body is not allowed")
    return Decision(True, "exec start")


def _list_containers(match: re.Match[str], query: Mapping[str, str], body: bytes,
                     is_managed: IsManaged) -> Decision:
    _no_body(body)
    if not set(query) <= {"all", "filters"} or query.get("all", "1") not in ("0", "1"):
        raise _Denied("query is not allowed")
    if "filters" not in query:
        raise _Denied(f"the {_MANAGED_FILTER} label filter is required")
    filters = _json_object(query["filters"].encode("utf-8"))
    labels = filters.get("label") if set(filters) == {"label"} else None
    if not isinstance(labels, dict) or not all(value is True for value in labels.values()):
        raise _Denied("only label filters are allowed")
    if _MANAGED_FILTER not in labels:
        raise _Denied(f"the {_MANAGED_FILTER} label filter is required")
    return Decision(True, "list managed containers")


def _container_op(name: str, expected_query: Mapping[str, str] | None = None) -> Handler:
    def handler(match: re.Match[str], query: Mapping[str, str], body: bytes, is_managed: IsManaged) -> Decision:
        _exact_query(query, expected_query)
        _no_body(body)
        _managed(match["ref"], is_managed)
        return Decision(True, name)

    return handler


def _plain(name: str) -> Handler:
    def handler(match: re.Match[str], query: Mapping[str, str], body: bytes, is_managed: IsManaged) -> Decision:
        _exact_query(query)
        _no_body(body)
        return Decision(True, name)

    return handler


def _image_inspect(match: re.Match[str], query: Mapping[str, str], body: bytes, is_managed: IsManaged) -> Decision:
    _exact_query(query)
    _no_body(body)
    if not DIGEST_RE.fullmatch(match["ref"]):
        raise _Denied("image must be pinned by digest")
    return Decision(True, "image inspect")


_CONTAINER = f"/containers/(?P<ref>{_CONTAINER_RE.pattern})"
_ROUTES: tuple[tuple[str, re.Pattern[str], Handler], ...] = (
    ("HEAD", re.compile(r"/_ping"), _plain("ping")),
    ("GET", re.compile(r"/version"), _plain("version")),
    ("GET", re.compile(r"/images/(?P<ref>.+)/json"), _image_inspect),
    ("POST", re.compile(r"/containers/create"), _create),
    ("GET", re.compile(r"/containers/json"), _list_containers),
    ("POST", re.compile(_CONTAINER + "/start"), _container_op("start")),
    ("POST", re.compile(_CONTAINER + "/wait"), _container_op("wait", {"condition": "next-exit"})),
    ("GET", re.compile(_CONTAINER + "/json"), _container_op("inspect")),
    ("POST", re.compile(_CONTAINER + "/exec"), _exec_create),
    ("DELETE", re.compile(_CONTAINER), _container_op("remove", {"force": "1"})),
    ("POST", re.compile(exec_path("start")), _exec_start),
    ("GET", re.compile(exec_path("json")), _plain("exec inspect")),
)

__all__ = ["MAX_BODY_BYTES", "MAX_MEMORY_BYTES", "MAX_NANO_CPUS", "MAX_PIDS_LIMIT", "Decision", "Handler", "IsManaged",
           "decide"]
