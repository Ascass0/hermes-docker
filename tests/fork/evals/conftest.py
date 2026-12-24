"""Gate and image fixture for the real-Docker evals (04-medicion-y-ci, "Evals del mecanismo")."""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from tests.fork.evals.helpers import EVAL_LABEL, docker
from tests.fork.evals.proxy_harness import PROXY_LABEL, ProxyUnavailable, start_proxy, stop_proxy
from tools.container_runner.contract import DIGEST_RE

FALLBACK_IMAGE = "debian:bookworm-slim"


def _docker_usable() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return docker("version", "--format", "{{.Server.Version}}", timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def pytest_collection_modifyitems(config, items):
    if os.environ.get("FORK_EVALS") != "1":
        reason = "F-001 evals need real Docker: set FORK_EVALS=1"
    elif not _docker_usable():
        reason = "F-001 evals need a usable Docker daemon (docker version failed)"
    else:
        return
    skip = pytest.mark.skip(reason=reason)
    for item in items:
        if "tests/fork/evals" in str(item.fspath).replace(os.sep, "/"):
            item.add_marker(skip)


def _digest_ref(image: str) -> str | None:
    result = docker("image", "inspect", "--format", "{{json .RepoDigests}}", image)
    if result.returncode != 0:
        return None
    for ref in json.loads(result.stdout) or []:
        if DIGEST_RE.match(ref):
            return ref
    return None


def _has_bash_and_sleep(ref: str) -> bool:
    """bash is present and the image's own entrypoint passes ``sleep`` through (the runner runs ``sleep infinity``)."""
    shell = docker("run", "--rm", "--pull=never", "--entrypoint", "bash", ref, "-c", "command -v sleep", timeout=120)
    return shell.returncode == 0 and docker("run", "--rm", "--pull=never", ref, "sleep", "0", timeout=120).returncode == 0


def _find_local_image() -> str | None:
    listing = docker("image", "ls", "--format", "{{.Repository}}:{{.Tag}}")
    for name in listing.stdout.split():
        if name.startswith("<none>") or name.endswith(":<none>"):
            continue
        ref = _digest_ref(name)
        if ref and _has_bash_and_sleep(ref):
            return ref
    return None


@pytest.fixture(scope="session")
def eval_image() -> str:
    """Digest-pinned image with bash; the only place that may pull (the runner never does)."""
    configured = os.environ.get("FORK_EVAL_IMAGE")
    if configured:
        if not DIGEST_RE.match(configured):
            pytest.skip("FORK_EVAL_IMAGE must be <name>@sha256:<64 hex>")
        return configured
    ref = _find_local_image()
    if ref:
        return ref
    if docker("pull", FALLBACK_IMAGE, timeout=600).returncode == 0:
        ref = _digest_ref(FALLBACK_IMAGE)
        if ref and _has_bash_and_sleep(ref):
            return ref
    pytest.skip("no local image with a RepoDigest and bash, and the fallback pull failed")


@pytest.fixture(scope="session")
def socket_proxy() -> str:
    """``docker_host`` of a real socket proxy in front of the host daemon; every runner eval goes through it."""
    try:
        handle = start_proxy()
    except ProxyUnavailable as exc:
        pytest.skip(f"no usable socket proxy for the evals: {exc}")
    yield handle.docker_host
    stop_proxy(handle)


@pytest.fixture(scope="session", autouse=True)
def _no_eval_containers_left():
    yield
    if os.environ.get("FORK_EVALS") != "1" or not _docker_usable():
        return
    ids = docker("ps", "-a", "-q", "--filter", "label=container-runner.managed=1",
                 "--filter", EVAL_LABEL).stdout.split()
    if ids:
        docker("rm", "-f", *ids)
    left = docker("ps", "-a", "-q", "--filter", "label=container-runner.managed=1",
                 "--filter", EVAL_LABEL).stdout.split()
    proxies = docker("ps", "-a", "-q", "--filter", PROXY_LABEL).stdout.split()
    if proxies:
        docker("rm", "-f", *proxies)
    assert not left, f"eval containers left behind: {left}"
    assert not proxies, f"eval proxy containers left behind: {proxies}"
