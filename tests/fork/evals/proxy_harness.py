"""Starts the Docker socket proxy as a container for the F-001 evals (AC-13, AC-14; ADR-005)."""

from __future__ import annotations

import os
import shutil
import socket
import stat
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from tests.fork.evals.helpers import docker

PROXY_IMAGE = "container-runner-socket-proxy:dev"
PROXY_LABEL_KEY = "container-runner.evals-proxy"  # deliberately not container-runner.managed: the harness owns it
PROXY_LABEL = f"label={PROXY_LABEL_KEY}=1"
PROXY_SOCKET = "proxy.sock"  # the name must not contain "docker.sock" (the contract refuses it)
UPSTREAM_SOCKET = "/var/run/docker-upstream.sock"
REPO_ROOT = Path(__file__).resolve().parents[3]
START_SECONDS = 30


class ProxyUnavailable(RuntimeError):
    """The harness cannot provide a proxy; the message says why."""


@dataclass
class ProxyHandle:
    directory: str
    container: str
    docker_host: str


def daemon_socket() -> str:
    """The host daemon socket, from DOCKER_HOST or the current context; never assumed."""
    endpoint = os.environ.get("DOCKER_HOST") or docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}").stdout.strip()
    if not endpoint.startswith("unix://"):
        raise ProxyUnavailable(f"the Docker endpoint {endpoint!r} is not a unix socket")
    path = endpoint[len("unix://"):]
    if not os.path.exists(path) or not stat.S_ISSOCK(os.stat(path).st_mode):
        raise ProxyUnavailable(f"{path} is not a socket")
    return path


def ensure_image() -> None:
    """Always build: the image carries a copy of the code, and a stale one hides proxy regressions (cached, so cheap)."""
    built = docker("build", "-f", "fork/docker/socket-proxy.Dockerfile", "-t", PROXY_IMAGE, str(REPO_ROOT),
                   timeout=900)
    if built.returncode != 0:
        raise ProxyUnavailable(f"building {PROXY_IMAGE} failed: {built.stderr.strip()[-500:]}")


def _run_args(name: str, directory: str, upstream: str) -> list[str]:
    st = os.stat(upstream)
    return [
        "run", "-d", "--pull=never", f"--name={name}", f"--label={PROXY_LABEL_KEY}=1",
        # Eval-only deviation: the image runs as 10001, which could not give the host-side runner access
        # to the socket it creates in the shared directory. The reference deployment keeps the image user.
        f"--user={os.getuid()}:{os.getgid()}", f"--group-add={st.st_gid}",
        "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--tmpfs=/tmp", f"--volume={upstream}:{UPSTREAM_SOCKET}", f"--volume={directory}:/run/container-runner",
        PROXY_IMAGE, "--listen", f"/run/container-runner/{PROXY_SOCKET}", "--upstream", UPSTREAM_SOCKET,
    ]


def _accepts(path: str) -> bool:
    with socket.socket(socket.AF_UNIX) as probe:
        probe.settimeout(1)
        try:
            probe.connect(path)
        except OSError:
            return False
    return True


def _wait_ready(path: str, name: str) -> None:
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        if os.path.exists(path) and _accepts(path):
            return
        time.sleep(0.1)
    logs = docker("logs", name).stderr[-500:]
    raise ProxyUnavailable(f"the proxy did not accept connections in {START_SECONDS}s: {logs}")


def stop_proxy(handle: ProxyHandle) -> None:
    docker("rm", "-f", handle.container)
    shutil.rmtree(handle.directory, ignore_errors=True)


def start_proxy() -> ProxyHandle:
    """Start the proxy container; on any failure what was created is removed before raising."""
    upstream = daemon_socket()
    ensure_image()
    directory = tempfile.mkdtemp(prefix="dkp-", dir="/tmp")  # short: AF_UNIX paths are limited to ~104 chars
    handle = ProxyHandle(directory, f"container-runner-evals-proxy-{uuid.uuid4().hex[:12]}",
                         f"unix://{directory}/{PROXY_SOCKET}")
    try:
        started = docker(*_run_args(handle.container, directory, upstream))
        if started.returncode != 0:
            raise ProxyUnavailable(f"starting the proxy failed: {started.stderr.strip()}")
        _wait_ready(f"{directory}/{PROXY_SOCKET}", handle.container)
    except BaseException:
        stop_proxy(handle)
        raise
    return handle
