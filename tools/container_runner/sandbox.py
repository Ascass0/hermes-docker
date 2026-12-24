"""Terminal backend over the per-task sandbox (ADR-004): tools run with ``docker exec`` in it, nowhere else."""

from __future__ import annotations

from tools.container_runner.docker_args import WORKDIR
from tools.container_runner.lifecycle import Sandbox, SandboxClosed, SandboxError
from terminal_backends.environment import BaseEnvironment
from terminal_backends.environment_output import _ThreadedProcessHandle
from terminal_backends.remote_common import bash_argv

SANDBOX_ERROR_EXIT = 126


class ContainerEnvironment(BaseEnvironment):
    """``BaseEnvironment`` bound to one already created ``Sandbox``.

    ``owns_sandbox`` decides whether ``cleanup`` destroys it. A task's environment does not own it
    (F-001 step 7): terminal cache evictions such as the idle reaper or the per-turn cleanup must not
    destroy the sandbox under a running child; the release hook does.
    """

    _stdin_mode = "payload"

    def __init__(self, sandbox: Sandbox, *, timeout: int, cwd: str = WORKDIR, owns_sandbox: bool = True):
        super().__init__(cwd=cwd, timeout=timeout)
        self._sandbox = sandbox
        self._owns_sandbox = owns_sandbox
        self.init_session()

    def _run_bash(self, cmd_string: str, *, login: bool = False, timeout: int = 120,
                  stdin_data: str | None = None) -> _ThreadedProcessHandle:
        if self._sandbox.closed:
            raise SandboxClosed(f"sandbox {self._sandbox.sandbox_id} is closed")
        # The base expects stdout and stderr interleaved in one stream.
        argv = bash_argv(f"exec 2>&1\n{cmd_string}", login)

        def exec_fn() -> tuple[str, int]:
            try:
                result = self._sandbox.exec(argv, stdin=stdin_data, timeout=timeout)
            except SandboxError as exc:
                return f"[sandbox error: {exc}]", SANDBOX_ERROR_EXIT
            return (result.stdout or "") + (result.stderr or ""), result.returncode

        return _ThreadedProcessHandle(exec_fn)

    def cleanup(self) -> None:
        """Destroy the sandbox only when this environment owns it."""
        if self._owns_sandbox:
            self._sandbox.destroy()
