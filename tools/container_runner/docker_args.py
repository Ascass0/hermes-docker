"""``docker run`` argument vector for the task sandbox (F-001, ADR-004 decision 3).

Built as a list from the validated contract only; nothing from the model or the task
reaches it. ``check_run_args`` re-validates a vector before the container is created.
"""

from __future__ import annotations

import re

from tools.container_runner.contract import DIGEST_RE, Contract
from tools.container_runner.labels import MANAGED, RUNNER_NAME, REQUIRED_LABELS

NAME_PREFIX = f"{RUNNER_NAME}-"
WORKDIR = "/work"
TMP_SIZE = "256m"
WORK_SIZE = "1g"
WAIT_COMMAND = ["sleep", "infinity"]

_USER_RE = re.compile(r"^([0-9]+):([0-9]+)$")
_NAME_RE = re.compile("^" + re.escape(NAME_PREFIX) + r"[0-9a-f]{32}$")
_PIDS_RE = re.compile(r"^[1-9][0-9]*$")
# Size 0 would mean "unbounded" to the kernel, and uid/gid 0 a root-owned mount: both excluded.
_TMPFS_OPTIONS_RE = re.compile(
    r"rw,nosuid,size=(?P<size>[1-9][0-9]{0,12})(?P<unit>[kmg]?),uid=[1-9][0-9]{0,9},gid=[1-9][0-9]{0,9}")
_TMPFS_UNITS = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3}
MAX_TMPFS_BYTES = 1024**3
_FLAGS = {"-d", "--init", "--read-only"}
_VALUED = {
    "--name", "--user", "--cap-drop", "--security-opt", "--pids-limit", "--cpus", "--memory",
    "--network", "--tmpfs", "--workdir", "--label", "--pull", "--runtime",
}


class RunArgsError(ValueError):
    """The run vector violates a sandbox invariant (fail closed)."""


def build_run_args(contract: Contract, *, labels: dict[str, str], sandbox_id: str,
                   uid: int, gid: int) -> list[str]:
    """Arguments after ``docker`` for the given labels (built once by the caller); raises ``RunArgsError`` if unsafe."""
    if uid == 0 or gid == 0 or uid < 0 or gid < 0:
        raise RunArgsError("the sandbox user must not be root")
    owner = f"uid={uid},gid={gid}"
    args = [
        "run", "-d", "--init",
        f"--name={NAME_PREFIX}{sandbox_id}",
        f"--user={uid}:{gid}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        f"--pids-limit={contract.pids_limit}",
        f"--cpus={contract.cpus}",
        f"--memory={contract.memory}",
        f"--network={contract.network}",
        "--read-only",
        f"--tmpfs=/tmp:rw,nosuid,size={TMP_SIZE},{owner}",
        f"--tmpfs={WORKDIR}:rw,nosuid,size={WORK_SIZE},{owner}",
        f"--workdir={WORKDIR}",
    ]
    if contract.runtime != "default":
        args.append(f"--runtime={contract.runtime}")
    args += [f"--label={key}={value}" for key, value in labels.items()]
    args += ["--pull=never", contract.image, *WAIT_COMMAND]
    check_run_args(args)
    return args


def check_run_args(args: list[str]) -> None:
    """Allow-list check: any option outside the sandbox set (env, mounts, caps, devices...) is rejected."""
    if not args or args[0] != "run":
        raise RunArgsError("vector must start with 'run'")
    flags: set[str] = set()
    values: dict[str, list[str]] = {}
    index = 1
    while index < len(args) and args[index].startswith("-"):
        name, sep, value = args[index].partition("=")
        if name in _FLAGS and not sep:
            flags.add(name)
        elif name in _VALUED and sep:
            values.setdefault(name, []).append(value)
        else:
            raise RunArgsError(f"forbidden or malformed option: {name}")
        index += 1
    if index >= len(args):
        raise RunArgsError("image is missing")
    image, command = args[index], args[index + 1:]
    if not DIGEST_RE.fullmatch(image):
        raise RunArgsError("image must be pinned as <name>@sha256:<64 hex>")
    if command != WAIT_COMMAND:
        raise RunArgsError("the command must be the wait command")
    _check_options(flags, values)


def _single(values: dict[str, list[str]], name: str) -> str:
    found = values.get(name, [])
    if len(found) != 1:
        raise RunArgsError(f"{name} must be given exactly once")
    return found[0]


def _check_options(flags: set[str], values: dict[str, list[str]]) -> None:
    missing = _FLAGS - flags
    if missing:
        raise RunArgsError(f"missing required flag(s): {sorted(missing)}")
    if not _NAME_RE.match(_single(values, "--name")):
        raise RunArgsError(f"container name must be {NAME_PREFIX}<sandbox id>")
    match = _USER_RE.match(_single(values, "--user"))
    if not match or int(match[1]) == 0 or int(match[2]) == 0:
        raise RunArgsError("the sandbox user must be non-root uid:gid")
    if _single(values, "--cap-drop") != "ALL":
        raise RunArgsError("--cap-drop must be ALL")
    if _single(values, "--security-opt") != "no-new-privileges":
        raise RunArgsError("--security-opt must be no-new-privileges")
    if not _PIDS_RE.match(_single(values, "--pids-limit")):
        raise RunArgsError("--pids-limit must be a positive integer")
    _single(values, "--cpus")
    _single(values, "--memory")
    network = _single(values, "--network")
    if network == "host" or network.startswith("container:"):
        raise RunArgsError("the network must not share the host or another container")
    if _single(values, "--pull") != "never":
        raise RunArgsError("--pull must be never")
    if _single(values, "--workdir") != WORKDIR:
        raise RunArgsError(f"--workdir must be {WORKDIR}")
    if "--runtime" in values and (len(values["--runtime"]) != 1 or values["--runtime"][0] == "default"):
        raise RunArgsError("--runtime is only allowed for a non-default runtime")
    _check_tmpfs(values.get("--tmpfs", []))
    _check_labels(values.get("--label", []))


def _check_tmpfs(specs: list[str]) -> None:
    """Exactly the options ``build_run_args`` emits: no exec/suid/dev, a bounded size, a non-root owner.

    The socket proxy applies this to untrusted create bodies too (ADR-005 decision 4).
    """
    targets = sorted(spec.split(":", 1)[0] for spec in specs)
    if targets != sorted(["/tmp", WORKDIR]):
        raise RunArgsError("tmpfs must be exactly /tmp and /work")
    for spec in specs:
        match = _TMPFS_OPTIONS_RE.fullmatch(spec.split(":", 1)[1] if ":" in spec else "")
        if not match:
            raise RunArgsError("tmpfs options must be rw,nosuid,size=<n>[k|m|g],uid=<n>,gid=<n> with a non-root owner")
        if int(match["size"]) * _TMPFS_UNITS[match["unit"]] > MAX_TMPFS_BYTES:
            raise RunArgsError("tmpfs size exceeds 1g")


def _check_labels(specs: list[str]) -> None:
    # A second "=" makes the key ambiguous: "k=x=y" reads here as key "k", but Docker may store "k=x"
    # (a create body with the key "container-runner.agent=x" would pass as "container-runner.agent"; F-001 AC-14).
    if any(spec.count("=") != 1 for spec in specs):
        raise RunArgsError("label keys and values must not contain '='")
    labels = dict(spec.partition("=")[::2] for spec in specs)
    if len(labels) != len(specs) or set(labels) != set(REQUIRED_LABELS):
        raise RunArgsError("labels must be exactly the F-001 lifecycle set")
    if labels[MANAGED] != "1":
        raise RunArgsError(f"{MANAGED} must be 1")
