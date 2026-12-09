"""Reaper of orphan runner containers (F-001, "Reaper").

Unlike upstream's reaper (``hermes-agent=1`` and ``status=exited``) it only removes containers
labelled ``dockerai.managed=1`` and ``dockerai.agent=<agent>`` whose sandbox is not active in this
process and that are older than the grace period.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import threading
import time
from datetime import datetime
from typing import Callable

from tools.container_runner import labels, registry
from tools.container_runner.docker_cli import DockerUnavailable, run_docker

logger = logging.getLogger(__name__)

_FRACTION = re.compile(r"\.(\d{6})\d*")
_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop = threading.Event()


def _created_epoch(created: str) -> float:
    return datetime.fromisoformat(_FRACTION.sub(r".\1", created.replace("Z", "+00:00"))).timestamp()


def _list_ids(agent_label: str, run: Callable) -> list[str]:
    result = run(["ps", "-a", "-q", "--no-trunc",
                  "--filter", f"label={labels.MANAGED}=1",
                  "--filter", f"label={labels.AGENT}={agent_label}"])
    if result.returncode != 0:
        logger.warning("reaper: docker ps failed: %s", (result.stderr or "").strip())
        return []
    return result.stdout.split()


def _inspect(ids: list[str], run: Callable) -> list[dict]:
    result = run(["inspect", *ids])
    if result.returncode != 0:
        logger.warning("reaper: docker inspect failed: %s", (result.stderr or "").strip())
        return []
    try:
        return list(json.loads(result.stdout))
    except (ValueError, TypeError):
        logger.warning("reaper: docker inspect returned invalid JSON")
        return []


def reap_orphans(agent: str, *, grace_seconds: float = 60, run: Callable = run_docker,
                 now: Callable[[], float] = time.time) -> list[str]:
    """Remove this agent's orphan runner containers and return the removed ids."""
    agent_label = labels.sanitize_label_value(agent)
    ids = _list_ids(agent_label, run)
    if not ids:
        return []
    active = registry.active_ids()
    removed: list[str] = []
    for info in _inspect(ids, run):
        container_id = info.get("Id", "")
        found = (info.get("Config") or {}).get("Labels") or {}
        if found.get(labels.MANAGED) != "1" or found.get(labels.AGENT) != agent_label:
            continue
        if found.get(labels.SANDBOX_ID) in active:
            continue
        try:
            age = now() - _created_epoch(info["Created"])
        except (KeyError, ValueError):
            logger.warning("reaper: unreadable creation date, skipping %s", container_id[:12])
            continue
        if age <= grace_seconds:
            continue
        try:
            result = run(["rm", "-f", container_id])
        except (subprocess.SubprocessError, OSError, DockerUnavailable) as exc:
            logger.warning("reaper: could not remove %s: %s", container_id[:12], exc)
            continue
        if result.returncode == 0:
            removed.append(container_id)
            logger.info("reaper: removed orphan %s (sandbox %s)", container_id[:12],
                        found.get(labels.SANDBOX_ID))
        else:
            logger.warning("reaper: could not remove %s: %s", container_id[:12],
                           (result.stderr or "").strip())
    return removed


def _loop(agent: str, interval_seconds: float, stop: threading.Event, run: Callable) -> None:
    while not stop.is_set():
        try:
            reap_orphans(agent, run=run)
        except Exception:
            logger.exception("reaper: pass failed")
        stop.wait(interval_seconds)


def ensure_reaper_started(agent: str, interval_seconds: float = 300, *, run: Callable = run_docker) -> None:
    """Start the reaper thread once per process, on the ``run`` endpoint; later calls are no-ops."""
    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        _stop.clear()
        _thread = threading.Thread(target=_loop, args=(agent, interval_seconds, _stop, run),
                                   name="container-runner-reaper", daemon=True)
        _thread.start()


def stop_reaper(timeout: float = 5) -> None:
    """Stop the periodic pass and join its thread for up to ``timeout`` seconds (used by tests and shutdown)."""
    global _thread
    with _lock:
        thread, _thread = _thread, None
    _stop.set()
    if thread is not None:
        thread.join(timeout)
