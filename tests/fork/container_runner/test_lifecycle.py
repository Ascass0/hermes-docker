# F-001: sandbox lifecycle with a simulated Docker client (no Docker).
import json
import subprocess
import sys
import threading

import pytest

from tools.container_runner import Contract, registry
from tools.container_runner import docker_cli, lifecycle
from tools.container_runner import labels as lb
from tools.container_runner.lifecycle import Sandbox, SandboxClosed, SandboxError, create_sandbox
from tools.container_runner.verify import memory_bytes, nano_cpus

from tests.fork.container_runner.test_verify import IMAGE_ENV, REQUIREMENT_VIOLATIONS

DIGEST = "img@sha256:" + "ab" * 32
CONTRACT = Contract(DIGEST, 1, "1g", 256, 600)
CONTAINER_ID = "f" * 64
ENV_OPTIONS = ("-e", "--env", "--env-file")


class FakeCapacity:
    def __init__(self):
        self.acquired, self.released = [], []

    def acquire(self, agent, engine, weight=1):
        permit = (agent, engine, len(self.acquired))
        self.acquired.append(permit)
        return permit

    def release(self, permit):
        self.released.append(permit)


class FakeDocker:
    """Simulated CLI: ``docker inspect`` reflects what ``docker run`` was asked for."""

    def __init__(self, *, mutate=None, fail=None, exec_result=None, stdout=None):
        self.calls = []
        self.mutate = mutate
        self.fail = fail or {}
        self.stdout = stdout or {}
        self.exec_result = exec_result
        self.run_args = None

    def __call__(self, args, *, timeout, runner=None):
        self.calls.append(list(args))
        verb = args[0]
        if verb == "run":
            self.run_args = list(args)
        if verb in self.fail:
            outcome = self.fail[verb]
            if isinstance(outcome, BaseException):
                raise outcome
            return subprocess.CompletedProcess(args, outcome[0], "", outcome[1])
        if verb in self.stdout:
            return subprocess.CompletedProcess(args, 0, self.stdout[verb], "")
        if verb == "run":
            return subprocess.CompletedProcess(args, 0, CONTAINER_ID + "\n", "")
        if verb == "image":
            return subprocess.CompletedProcess(args, 0, json.dumps(IMAGE_ENV), "")
        if verb == "inspect":
            doc = self._inspect()
            if self.mutate:
                self.mutate(doc)
            return subprocess.CompletedProcess(args, 0, json.dumps([doc]), "")
        if verb == "exec":
            return self.exec_result(args) if self.exec_result else subprocess.CompletedProcess(args, 0, "ok\n", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    def verbs(self):
        return [call[0] for call in self.calls]

    def _inspect(self):
        opts = {}
        for arg in self.run_args[1:]:
            if arg.startswith("-"):
                name, _, value = arg.partition("=")
                opts.setdefault(name, []).append(value)
        image = next(a for a in self.run_args[1:] if not a.startswith("-"))
        tmpfs = dict(spec.split(":", 1) for spec in opts["--tmpfs"])
        return {
            "Name": "/" + opts["--name"][0],
            "Config": {"Image": image, "User": opts["--user"][0], "Env": list(IMAGE_ENV),
                       "Labels": dict(spec.partition("=")[::2] for spec in opts["--label"])},
            "HostConfig": {
                "CapDrop": opts["--cap-drop"], "CapAdd": None, "SecurityOpt": opts["--security-opt"],
                "ReadonlyRootfs": "--read-only" in opts, "NetworkMode": opts["--network"][0],
                "PidsLimit": int(opts["--pids-limit"][0]), "Memory": memory_bytes(opts["--memory"][0]),
                "NanoCpus": nano_cpus(opts["--cpus"][0]), "Init": "--init" in opts, "Privileged": False,
                "Binds": None, "Devices": [], "Mounts": None, "Tmpfs": tmpfs,
                "Runtime": opts.get("--runtime", ["runc"])[0],
            },
            "Mounts": [],
        }


def _create(docker, capacity=None, **over):
    kw = dict(agent="default", subagent="researcher", task_id="t-1",
              capacity=capacity or FakeCapacity(), uid=1000, gid=1000, run=docker)
    return create_sandbox(over.pop("contract", CONTRACT), **{**kw, **over})


def _sandbox_id(docker):
    name = next(a for a in docker.run_args if a.startswith("--name="))
    return name.removeprefix("--name=dockerai-")


def _assert_rolled_back(docker, capacity, *, removed=True):
    assert capacity.released == capacity.acquired and len(capacity.acquired) == 1
    if removed:
        assert docker.calls[-1] == ["rm", "-f", f"dockerai-{_sandbox_id(docker)}"]
        assert _sandbox_id(docker) not in registry.active_ids()
    else:
        assert "run" not in docker.verbs() and "rm" not in docker.verbs()


def test_create_runs_inspects_verifies_and_registers():
    # verifies: F-001/AC-02
    docker, capacity = FakeDocker(), FakeCapacity()
    sandbox = _create(docker, capacity)
    assert docker.verbs() == ["run", "inspect", "image"]
    assert docker.calls[1] == ["inspect", "--type=container", CONTAINER_ID]
    assert sandbox.container_id == CONTAINER_ID and sandbox.sandbox_id in registry.active_ids()
    for name in lb.REQUIRED_LABELS:
        assert any(a.startswith(f"--label={name}=") for a in docker.run_args)
    assert capacity.acquired == [("default", "local", 0)] and capacity.released == []
    sandbox.destroy()


def test_success_destroy_removes_container_and_releases_permit():
    # verifies: F-001/AC-03
    docker, capacity = FakeDocker(), FakeCapacity()
    sandbox = _create(docker, capacity)
    sandbox.exec(["true"], timeout=5)
    sandbox.destroy()
    assert docker.calls[-1] == ["rm", "-f", f"dockerai-{sandbox.sandbox_id}"]
    assert capacity.released == capacity.acquired
    assert sandbox.sandbox_id not in registry.active_ids()


def test_destroy_is_idempotent():
    # verifies: F-001/AC-03
    docker, capacity = FakeDocker(), FakeCapacity()
    sandbox = _create(docker, capacity)
    sandbox.destroy()
    sandbox.destroy()
    assert docker.verbs().count("rm") == 1 and len(capacity.released) == 1


def test_error_in_task_still_removes_container():
    # verifies: F-001/AC-03
    docker = FakeDocker(exec_result=lambda args: subprocess.CompletedProcess(args, 2, "", "boom"))
    capacity = FakeCapacity()
    sandbox = _create(docker, capacity)
    assert sandbox.exec(["false"], timeout=5).returncode == 2
    sandbox.destroy()
    assert docker.verbs()[-1] == "rm" and capacity.released == capacity.acquired


def test_failed_rm_still_releases_and_unregisters_and_can_retry():
    # verifies: F-001/AC-03
    docker, capacity = FakeDocker(), FakeCapacity()
    sandbox = _create(docker, capacity)
    docker.fail["rm"] = (1, "permission denied")
    with pytest.raises(SandboxError):
        sandbox.destroy()
    assert sandbox.sandbox_id not in registry.active_ids() and capacity.released == capacity.acquired
    del docker.fail["rm"]
    sandbox.destroy()
    assert docker.verbs().count("rm") == 2 and len(capacity.released) == 1


def test_rm_of_already_gone_container_counts_as_removed():
    # verifies: F-001/AC-03
    docker = FakeDocker()
    sandbox = _create(docker)
    docker.fail["rm"] = (1, "Error response from daemon: No such container: x")
    sandbox.destroy()
    sandbox.destroy()
    assert docker.verbs().count("rm") == 1


def test_timeout_with_running_exec_removes_container_and_late_exec_cannot_run():
    # verifies: F-001/AC-03
    # verifies: F-001/AC-10
    entered, release = threading.Event(), threading.Event()

    def blocking(args):
        entered.set()
        release.wait(5)
        return subprocess.CompletedProcess(args, 0, "", "")

    docker, capacity = FakeDocker(exec_result=blocking), FakeCapacity()
    sandbox = _create(docker, capacity)
    sandbox._drain_timeout = 0.01
    worker = threading.Thread(target=sandbox.exec, args=(["long"],), kwargs={"timeout": 5})
    worker.start()
    assert entered.wait(5)
    sandbox.destroy()
    assert docker.verbs()[-1] == "rm" and capacity.released == capacity.acquired
    release.set()
    worker.join(5)
    with pytest.raises(SandboxClosed):
        sandbox.exec(["late"], timeout=5)
    assert docker.verbs().count("run") == 1 and docker.verbs().count("exec") == 1


def test_destroy_waits_for_active_exec_before_removing():
    # verifies: F-001/AC-03
    entered, release = threading.Event(), threading.Event()
    order = []

    def blocking(args):
        entered.set()
        release.wait(5)
        order.append("exec-done")
        return subprocess.CompletedProcess(args, 0, "", "")

    docker = FakeDocker(exec_result=blocking)
    sandbox = _create(docker)
    worker = threading.Thread(target=sandbox.exec, args=(["work"],), kwargs={"timeout": 5})
    worker.start()
    assert entered.wait(5)
    destroyer = threading.Thread(target=lambda: (sandbox.destroy(), order.append("removed")))
    destroyer.start()
    release.set()
    worker.join(5)
    destroyer.join(5)
    assert order == ["exec-done", "removed"]


def test_cancellation_during_creation_rolls_back_and_propagates():
    # verifies: F-001/AC-03
    docker, capacity = FakeDocker(fail={"inspect": KeyboardInterrupt()}), FakeCapacity()
    with pytest.raises(KeyboardInterrupt):
        _create(docker, capacity)
    _assert_rolled_back(docker, capacity)


def test_cancellation_during_exec_still_destroys():
    # verifies: F-001/AC-03
    def interrupted(args):
        raise KeyboardInterrupt

    docker, capacity = FakeDocker(exec_result=interrupted), FakeCapacity()
    sandbox = _create(docker, capacity)
    with pytest.raises(KeyboardInterrupt):
        sandbox.exec(["x"], timeout=5)
    sandbox.destroy()
    assert docker.verbs()[-1] == "rm" and capacity.released == capacity.acquired


@pytest.mark.parametrize("name", sorted(REQUIREMENT_VIOLATIONS))
def test_unverified_container_is_removed_and_task_fails(name):
    # verifies: F-001/AC-08
    docker, capacity = FakeDocker(mutate=REQUIREMENT_VIOLATIONS[name]), FakeCapacity()
    with pytest.raises(SandboxError):
        _create(docker, capacity)
    _assert_rolled_back(docker, capacity)
    assert "exec" not in docker.verbs()


@pytest.mark.parametrize("verb,outcome", [
    ("run", (125, "no such image")), ("inspect", (1, "error")), ("run", subprocess.TimeoutExpired("docker", 60)),
    ("inspect", subprocess.TimeoutExpired("docker", 60)),
])
def test_docker_failure_removes_what_was_created(verb, outcome):
    # verifies: F-001/AC-08
    docker, capacity = FakeDocker(fail={verb: outcome}), FakeCapacity()
    with pytest.raises(SandboxError):
        _create(docker, capacity)
    _assert_rolled_back(docker, capacity)


@pytest.mark.parametrize("verb,stdout", [
    ("run", ""), ("run", "not-an-id"), ("inspect", "not json"), ("inspect", "[]"), ("inspect", "[{}, {}]"),
])
def test_bad_docker_output_fails_closed(verb, stdout):
    # verifies: F-001/AC-08
    docker, capacity = FakeDocker(stdout={verb: stdout}), FakeCapacity()
    with pytest.raises(SandboxError):
        _create(docker, capacity)
    _assert_rolled_back(docker, capacity)


def test_undigested_image_creates_nothing():
    # verifies: F-001/AC-07
    docker, capacity = FakeDocker(), FakeCapacity()
    with pytest.raises(SandboxError):
        _create(docker, capacity, contract=Contract("img:latest", 1, "1g", 256, 600))
    _assert_rolled_back(docker, capacity, removed=False)


# unit: tools.container_runner (lifecycle)
def test_root_user_creates_nothing():
    docker, capacity = FakeDocker(), FakeCapacity()
    with pytest.raises(SandboxError):
        _create(docker, capacity, uid=0)
    _assert_rolled_back(docker, capacity, removed=False)


# unit: tools.container_runner (lifecycle)
def test_capacity_refusal_creates_nothing():
    class Refuse(FakeCapacity):
        def acquire(self, agent, engine, weight=1):
            raise RuntimeError("no capacity")

    docker = FakeDocker()
    with pytest.raises(SandboxError):
        _create(docker, Refuse())
    assert docker.calls == []


def test_no_env_options_in_any_docker_call(monkeypatch):
    # verifies: F-001/AC-05
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-secret")
    docker = FakeDocker()
    sandbox = _create(docker)
    sandbox.exec(["env"], stdin="data", timeout=5)
    sandbox.destroy()
    for call in docker.calls:
        assert not any(a in ENV_OPTIONS or a.startswith(("--env", "-e=")) for a in call)
        assert "not-a-real-secret" not in " ".join(call)
    exec_call = next(c for c in docker.calls if c[0] == "exec")
    assert exec_call[:4] == ["exec", "-i", "--workdir=/work", CONTAINER_ID] and exec_call[4:] == ["env"]


def test_exec_through_real_cli_wrapper_passes_stdin_and_minimal_env(monkeypatch, tmp_path):
    # verifies: F-001/AC-05
    fake = tmp_path / "docker"
    fake.write_text('#!/bin/sh\necho "$@" > "$OUT.args"\nenv > "$OUT.env"\ncat\n')
    fake.chmod(0o755)
    out = tmp_path / "seen"
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-secret")
    monkeypatch.setenv("OUT", str(out))
    monkeypatch.setattr(docker_cli, "find_docker", lambda: str(fake))
    monkeypatch.setattr(docker_cli, "_ENV_KEYS", (*docker_cli._ENV_KEYS, "OUT"))
    sandbox = Sandbox(CONTAINER_ID, "d" * 32, permit=None, capacity=FakeCapacity())
    assert sandbox.exec(["cat"], timeout=10).stdout == ""
    assert sandbox.exec(["cat"], stdin="payload", timeout=10).stdout == "payload"
    assert (tmp_path / "seen.args").read_text().split()[:3] == ["exec", "-i", "--workdir=/work"]
    assert "OPENAI_API_KEY" not in (tmp_path / "seen.env").read_text()


# unit: tools.container_runner (lifecycle)
def test_exec_timeout_is_a_sandbox_error():
    def slow(args):
        raise subprocess.TimeoutExpired("docker", 5)

    sandbox = _create(FakeDocker(exec_result=slow))
    with pytest.raises(SandboxError):
        sandbox.exec(["x"], timeout=5)
    sandbox.destroy()


# unit: tools.container_runner (lifecycle)
@pytest.mark.parametrize("cmd", [[], [1]])
def test_exec_rejects_malformed_arguments(cmd):
    sandbox = _create(FakeDocker())
    with pytest.raises(SandboxError):
        sandbox.exec(cmd, timeout=5)
    sandbox.destroy()


# unit: tools.container_runner (lifecycle)
@pytest.mark.parametrize("error", [OSError("exec format error"), docker_cli.DockerUnavailable("no docker")])
def test_exec_launch_failure_is_a_sandbox_error_with_the_cause(error):
    def broken(args):
        raise error

    sandbox = _create(FakeDocker(exec_result=broken))
    with pytest.raises(SandboxError, match=sandbox.sandbox_id) as caught:
        sandbox.exec(["x"], timeout=5)
    assert caught.value.__cause__ is error
    sandbox.destroy()


# unit: tools.container_runner (lifecycle)
def test_exec_uses_the_bounded_output_runner(monkeypatch):
    monkeypatch.setattr(lifecycle, "MAX_EXEC_OUTPUT_BYTES", 10)
    seen = {}

    def capture(args, *, timeout, runner=None):
        seen["runner"] = runner
        return subprocess.CompletedProcess(args, 0, "", "")

    sandbox = Sandbox(CONTAINER_ID, "d" * 32, permit=None, capacity=FakeCapacity(), run=capture)
    sandbox.exec(["x"], timeout=5)
    assert seen["runner"].func is docker_cli.run_bounded and seen["runner"].keywords["max_bytes"] == 10


# unit: tools.container_runner (docker_cli)
@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_bounded_output_is_truncated_with_a_visible_mark(stream):
    code = f"import sys; sys.{stream}.write('a' * 5_000_000)"
    result = docker_cli.run_bounded([sys.executable, "-c", code], timeout=60, env=docker_cli.docker_env(),
                                    input="", max_bytes=1000)
    assert getattr(result, stream) == "a" * 1000 + "\n[output truncated at 1000 bytes]"
    assert result.returncode != 0


# unit: tools.container_runner (docker_cli)
def test_bounded_output_under_the_cap_is_untouched_and_stdin_reaches_the_process():
    code = "import sys; d = sys.stdin.read(); sys.stdout.write(d); sys.stderr.write('warn'); sys.exit(3)"
    result = docker_cli.run_bounded([sys.executable, "-c", code], timeout=60, env=docker_cli.docker_env(),
                                    input="hello", max_bytes=1000)
    assert (result.stdout, result.stderr, result.returncode) == ("hello", "warn", 3)


def test_sandbox_is_registered_before_docker_run_so_a_slow_creation_is_not_an_orphan():
    # verifies: F-001/AC-12
    seen = {}

    class Recording(FakeDocker):
        def __call__(self, args, *, timeout, runner=None):
            if args[0] == "run":
                seen["registered"] = set(registry.active_ids())
            return super().__call__(args, timeout=timeout, runner=runner)

    docker = Recording()
    sandbox = _create(docker)
    assert sandbox.sandbox_id in seen["registered"]
    sandbox.destroy()


def test_a_failing_rollback_does_not_hide_the_creation_failure(caplog):
    # verifies: F-001/AC-08
    class BrokenRelease(FakeCapacity):
        def release(self, permit):
            raise RuntimeError("release broke")

    docker = FakeDocker(fail={"inspect": (1, "boom")})
    with pytest.raises(SandboxError, match="docker inspect failed"):
        create_sandbox(CONTRACT, agent="default", subagent="s", task_id="t-1", capacity=BrokenRelease(),
                       uid=1000, gid=1000, run=docker)
    assert "rollback failed" in caplog.text and "t-1" in caplog.text


def test_exec_failures_leave_a_trace_with_both_ids(caplog):
    # verifies: F-001/AC-03
    def slow(args):
        raise subprocess.TimeoutExpired("docker", 5)

    sandbox = Sandbox(CONTAINER_ID, "s" * 32, permit=None, capacity=FakeCapacity(), task_id="t-9",
                      run=FakeDocker(exec_result=slow))
    with pytest.raises(SandboxError):
        sandbox.exec(["x"], timeout=5)
    sandbox.destroy()
    with pytest.raises(SandboxClosed):
        sandbox.exec(["x"], timeout=5)
    assert caplog.text.count("sandbox_id=" + "s" * 32) >= 2 and "task_id=t-9" in caplog.text


def test_destroy_does_not_hold_the_lock_while_removing():
    # verifies: F-001/AC-10
    inside_rm, finish = threading.Event(), threading.Event()

    class SlowRm(FakeDocker):
        def __call__(self, args, *, timeout, runner=None):
            if args[0] == "rm":
                inside_rm.set()
                finish.wait(5)
            return super().__call__(args, timeout=timeout, runner=runner)

    sandbox = _create(SlowRm())
    destroyer = threading.Thread(target=sandbox.destroy)
    destroyer.start()
    assert inside_rm.wait(5)
    assert sandbox.closed is True  # would block if destroy held the condition during rm
    finish.set()
    destroyer.join(5)
