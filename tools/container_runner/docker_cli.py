"""Thin wrapper over the Docker CLI for the runner (F-001).

The CLI process gets a minimal environment: it needs to find the daemon, not the agent's secrets.
"""

from __future__ import annotations

import functools
import os
import subprocess
import threading
from typing import Callable, Sequence

from tools.container_runner.contract import ContractError
from tools.environments.docker import find_docker

_ENV_KEYS = ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "XDG_RUNTIME_DIR")


class DockerUnavailable(RuntimeError):
    """No docker CLI was found."""


def docker_env(host: str | None = None) -> dict[str, str]:
    """The minimal environment the Docker CLI gets, never the agent's secrets.

    With ``host`` the endpoint is pinned: ``DOCKER_HOST=<host>`` and no inherited DOCKER_HOST or
    DOCKER_CONTEXT (ADR-005, decision 5).
    """
    skip = ("DOCKER_HOST", "DOCKER_CONTEXT") if host else ()
    env = {key: os.environ[key] for key in _ENV_KEYS if key in os.environ and key not in skip}
    if host:
        env["DOCKER_HOST"] = host
    return env


def run_docker(args: Sequence[str], *, timeout: float = 60, host: str | None = None,
               runner: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> subprocess.CompletedProcess:
    """Run ``docker <args>`` and return the result without raising on a non-zero exit."""
    binary = find_docker()
    if not binary:
        raise DockerUnavailable("docker CLI not found")
    return runner([binary, *args], capture_output=True, text=True, timeout=timeout,
                  env=docker_env(host), check=False)


def docker_runner(host: str | None) -> Callable[..., subprocess.CompletedProcess]:
    """``run_docker`` bound to one endpoint (the contract's ``docker_host``).

    Without an endpoint it raises ``ContractError``: the CLI would otherwise inherit DOCKER_HOST or
    DOCKER_CONTEXT and could reach the daemon socket directly (FM-06; fail closed).
    """
    if not host:
        raise ContractError("delegation.container_runner.docker_host is required")
    return functools.partial(run_docker, host=host)


def run_bounded(cmd: Sequence[str], *, timeout: float, env: dict[str, str], input: str = "",
                max_bytes: int, **_: object) -> subprocess.CompletedProcess:
    """``subprocess.run`` stand-in keeping at most ``max_bytes`` per stream; past that the client is killed."""
    proc = subprocess.Popen(list(cmd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env)
    kept = {"stdout": bytearray(), "stderr": bytearray()}
    truncated: set[str] = set()

    def pump(name: str, stream) -> None:
        buf = kept[name]
        while chunk := stream.read1(65536):
            room = max_bytes - len(buf)
            buf += chunk[:room]
            if len(chunk) > room:
                truncated.add(name)
                proc.kill()
                return

    def feed() -> None:
        try:
            proc.stdin.write(input.encode())
            proc.stdin.close()
        except OSError:
            pass

    threads = [threading.Thread(target=pump, args=(n, getattr(proc, n)), daemon=True) for n in kept]
    threads.append(threading.Thread(target=feed, daemon=True))
    for thread in threads:
        thread.start()
    try:
        proc.wait(timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise subprocess.TimeoutExpired(list(cmd), timeout) from None
    finally:
        for thread in threads:
            thread.join()
        proc.stdout.close()
        proc.stderr.close()
    text = {n: bytes(b).decode(errors="replace")
            + (f"\n[output truncated at {max_bytes} bytes]" if n in truncated else "") for n, b in kept.items()}
    return subprocess.CompletedProcess(list(cmd), proc.returncode, text["stdout"], text["stderr"])
