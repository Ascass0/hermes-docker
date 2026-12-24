# F-001: ContainerEnvironment, the fork's own BaseEnvironment backend (ADR-004), without Docker.
import inspect
import subprocess

import pytest

from tools.container_runner.lifecycle import Sandbox, SandboxClosed
from tools.container_runner.sandbox import SANDBOX_ERROR_EXIT, ContainerEnvironment
from terminal_backends.environment import BaseEnvironment

CONTAINER_ID = "e" * 64
SID = "e" * 32
ENV_OPTIONS = ("-e", "--env", "--env-file")


class Capacity:
    def __init__(self):
        self.released = []

    def acquire(self, agent, engine, weight=1):
        return "permit"

    def release(self, permit):
        self.released.append(permit)


class Docker:
    """Simulated CLI: ``exec`` runs ``handler(argv after the container id, stdin)``."""

    def __init__(self, handler=None):
        self.calls = []
        self.stdins = []
        self.handler = handler or (lambda argv, stdin: (0, "", ""))

    def __call__(self, args, *, timeout, runner=None):
        self.calls.append(list(args))
        if args[0] != "exec":
            return subprocess.CompletedProcess(args, 0, "", "")
        stdin = runner.keywords["input"]
        self.stdins.append(stdin)
        code, out, err = self.handler(args[4:], stdin)
        return subprocess.CompletedProcess(args, code, out, err)

    def verbs(self):
        return [c[0] for c in self.calls]


def _env(docker=None, capacity=None):
    docker = docker or Docker()
    sandbox = Sandbox(CONTAINER_ID, SID, permit="permit", capacity=capacity or Capacity(), run=docker)
    return ContainerEnvironment(sandbox, timeout=30), sandbox, docker


# unit: tools.container_runner (sandbox)
def test_backend_implements_the_current_base_environment_contract():
    # ADR-004: a sync that changes the BaseEnvironment interface used by the backend must break this test.
    assert BaseEnvironment.__abstractmethods__ == frozenset({"cleanup"})
    assert ContainerEnvironment.__abstractmethods__ == frozenset()
    for name in (*BaseEnvironment.__abstractmethods__, "_run_bash"):
        assert name in ContainerEnvironment.__dict__, name
    base_params = inspect.signature(BaseEnvironment._run_bash).parameters
    own_params = inspect.signature(ContainerEnvironment._run_bash).parameters
    assert list(own_params) == list(base_params)
    assert [p.kind for p in own_params.values()] == [p.kind for p in base_params.values()]
    assert list(inspect.signature(BaseEnvironment.__init__).parameters)[:4] == ["self", "cwd", "timeout", "env"]
    assert {"execute", "init_session", "_wait_for_process"} <= set(dir(BaseEnvironment))
    assert BaseEnvironment._stdin_mode in ("pipe", "payload", "heredoc")
    assert ContainerEnvironment.is_local is False and ContainerEnvironment.uses_host_filesystem is False


def test_init_session_and_commands_run_only_through_docker_exec():
    # verifies: F-001/AC-02
    env, _, docker = _env(Docker(lambda argv, stdin: (0, "hello\n", "")))
    result = env.execute("echo hello")
    assert result["returncode"] == 0 and "hello" in result["output"]
    assert set(docker.verbs()) == {"exec"}
    for call in docker.calls:
        assert call[:4] == ["exec", "-i", "--workdir=/work", CONTAINER_ID]
        assert call[4] == "bash" and call[-1].startswith("exec 2>&1\n")
    env.cleanup()


# unit: tools.container_runner (sandbox)
def test_stdout_and_stderr_are_both_returned():
    env, _, _ = _env(Docker(lambda argv, stdin: (3, "out\n", "err\n")))
    result = env.execute("x")
    assert result["returncode"] == 3 and "out" in result["output"] and "err" in result["output"]
    env.cleanup()


def test_stdin_payload_reaches_exec_and_is_never_inherited():
    # verifies: F-001/AC-05
    env, _, docker = _env()
    env.execute("cat", stdin_data="payload")
    assert "payload" in docker.stdins
    assert all(stdin in ("", "payload") for stdin in docker.stdins)
    env.cleanup()


def test_no_env_options_reach_docker_exec(monkeypatch):
    # verifies: F-001/AC-05
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-secret")
    env, _, docker = _env()
    env.execute("env")
    env.cleanup()
    for call in docker.calls:
        assert not any(a in ENV_OPTIONS or a.startswith(("--env", "-e=")) for a in call[:4])
        assert "not-a-real-secret" not in " ".join(call)


@pytest.mark.parametrize("outcome", ["success", "error"])
def test_cleanup_removes_container_and_releases_permit(outcome):
    # verifies: F-001/AC-03
    capacity = Capacity()
    code = 0 if outcome == "success" else 1
    env, sandbox, docker = _env(Docker(lambda argv, stdin: (code, "", "")), capacity)
    assert env.execute("task")["returncode"] == code
    env.cleanup()
    assert docker.calls[-1] == ["rm", "-f", f"container-runner-{SID}"] and capacity.released == ["permit"]
    assert sandbox.closed


def test_cleanup_is_idempotent():
    # verifies: F-001/AC-03
    capacity = Capacity()
    env, _, docker = _env(capacity=capacity)
    env.cleanup()
    env.cleanup()
    assert docker.verbs().count("rm") == 1 and capacity.released == ["permit"]


def test_late_command_after_cleanup_fails_and_creates_nothing():
    # verifies: F-001/AC-10
    env, _, docker = _env()
    env.cleanup()
    calls = len(docker.calls)
    with pytest.raises(SandboxClosed):
        env.execute("rm -rf /work")
    assert len(docker.calls) == calls and "run" not in docker.verbs()


def test_exec_failure_inside_handle_becomes_error_output():
    # verifies: F-001/AC-10
    env, sandbox, _ = _env()
    proc = env._run_bash("true")
    proc.wait(5)
    original = sandbox.exec

    def closed_exec(*args, **kwargs):
        raise SandboxClosed("sandbox is closed")

    sandbox.exec = closed_exec
    proc = env._run_bash("true")
    assert proc.wait(5) == SANDBOX_ERROR_EXIT
    assert "sandbox error" in proc.stdout.read()
    sandbox.exec = original
    env.cleanup()
