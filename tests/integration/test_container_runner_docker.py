"""F-001: container runner prototype against a real Docker daemon.

Rules for this file (the daemon is a shared developer machine): every resource it creates carries
``dockerai.managed=1`` and either a ``crtest-<run id>`` task id or ``dockerai.test=<run id>``; every one is removed
in a ``finally``-style fixture; nothing is pulled, pruned or touched by name pattern. Skipped when there is no
daemon or the pinned test image is not already local.
"""

from __future__ import annotations

import contextvars
import json
import subprocess
import threading
import uuid
from types import SimpleNamespace

import pytest

from tools import delegate_tool
from tools.container_runner import lifecycle
from tools.container_runner.policy import label_value
from tools.environments import docker as docker_env
from tools.terminal_scope import get_terminal_scope

pytestmark = pytest.mark.integration

TEST_IMAGE = "debian@sha256:99c0b25c46d0214d5a2091092e7908907dcaecd6a962cde0ac700acee222b6f3"
RUN_ID = uuid.uuid4().hex[:8]


def _docker(*args: str, check: bool = False, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=timeout, check=check)


def _task_containers(task_id: str) -> list[str]:
    out = _docker("ps", "-a", "-q", "--filter", "label=dockerai.managed=1",
                  "--filter", f"label=dockerai.task-id={task_id}").stdout
    return out.split()


@pytest.fixture(scope="module")
def docker_ready():
    try:
        version = _docker("version", "--format", "{{.Server.Version}}", timeout=10)
        image = _docker("image", "inspect", "--format", "{{.Id}}", TEST_IMAGE, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        pytest.skip(f"docker not usable: {exc}")
    if version.returncode != 0:
        pytest.skip("docker daemon not reachable")
    if image.returncode != 0:
        pytest.skip(f"test image {TEST_IMAGE} is not local (the tests never pull)")


@pytest.fixture
def tracker(docker_ready):
    """Ids of everything a test created; removed afterwards, also when the test failed."""
    created = SimpleNamespace(tasks=[], containers=[], volumes=[])
    yield created
    for task_id in created.tasks:
        for cid in _task_containers(task_id):
            _docker("rm", "-f", cid)
    for name in created.containers:
        _docker("rm", "-f", name)
    for name in created.volumes:
        _docker("volume", "rm", "-f", name)


@pytest.fixture
def runner(monkeypatch, tracker):
    """Runner enabled with the test image; records every docker command upstream issues."""
    monkeypatch.setattr(delegate_tool, "_load_config", lambda: {
        "container_runner": {"enabled": True, "image": TEST_IMAGE}})
    monkeypatch.setattr("tools.delegate_tool_config._get_worktree_isolation", lambda: False)
    # Upstream's cgroup probe is an unlabeled `docker run --rm`; pre-seed its cache so it never runs here.
    monkeypatch.setattr(docker_env, "_cgroup_limits_ok", True)
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret")
    monkeypatch.setenv("TERMINAL_DOCKER_FORWARD_ENV", json.dumps(["OPENAI_API_KEY"]))  # worst-case parent policy
    docker_calls: list[list[str]] = []
    real_run, real_popen = subprocess.run, subprocess.Popen

    def _is_docker(cmd) -> bool:
        return isinstance(cmd, list) and bool(cmd) and str(cmd[0]).endswith("docker")

    def spy_run(cmd, *a, **k):
        if _is_docker(cmd):
            docker_calls.append(list(cmd))
        return real_run(cmd, *a, **k)

    class SpyPopen(real_popen):
        def __init__(self, cmd, *a, **k):
            if _is_docker(cmd):
                docker_calls.append(list(cmd))
            super().__init__(cmd, *a, **k)

    monkeypatch.setattr(subprocess, "run", spy_run)
    monkeypatch.setattr(subprocess, "Popen", SpyPopen)
    yield SimpleNamespace(docker_calls=docker_calls)


def _new_task(tracker, name: str) -> str:
    task_id = f"crtest-{RUN_ID}-{name}-{uuid.uuid4().hex[:6]}"
    tracker.tasks.append(task_id)
    return task_id


def _terminal(command: str, task_id: str) -> dict:
    from tools.terminal_tool import terminal_tool
    return json.loads(terminal_tool(command, task_id=task_id))


def _inspect(cid: str) -> dict:
    return json.loads(_docker("inspect", cid, check=True).stdout)[0]


def _assert_unlabeled_launchers_absent(docker_calls) -> None:
    """Failure mode 4: nothing upstream launched without dockerai labels, nothing pulled, no `--rm` probes."""
    for argv in docker_calls:
        verb = argv[1] if len(argv) > 1 else ""
        assert verb != "pull", argv
        if verb == "run":
            assert "dockerai.managed=1" in argv, f"unlabeled container launch: {argv}"
            assert "--rm" not in argv, argv


# --- prepare -> terminal -> release -------------------------------------------------------------------

def test_container_exists_during_task_is_hardened_and_is_removed_after(runner, tracker):
    # F-001: own container, image by digest, dockerai.* labels, none network, read-only rootfs, rm after release.
    task_id = _new_task(tracker, "life")
    lifecycle.prepare(SimpleNamespace(), task_id)
    try:
        result = _terminal("echo sandbox-ok; cat /proc/1/comm; env", task_id)
        assert "sandbox-ok" in result["output"]
        [cid] = _task_containers(task_id)
        info = _inspect(cid)
        host = info["HostConfig"]
        assert info["Config"]["Image"] == TEST_IMAGE
        assert host["NetworkMode"] == "none"
        assert host["ReadonlyRootfs"] is True
        assert host["Init"] is True
        assert "ALL" in (host["CapDrop"] or [])
        assert "no-new-privileges" in " ".join(host["SecurityOpt"] or [])
        labels = info["Config"]["Labels"]
        assert labels["dockerai.managed"] == "1" and labels["dockerai.kind"] == "subagent"
        assert labels["dockerai.task-id"] == task_id and labels["dockerai.agent"]
        # Failure mode 7: fixed hermes-* labels and name stay; dockerai.* ride along.
        assert labels["hermes-agent"] == "1" and info["Name"].lstrip("/").startswith("hermes-")
        # Secrets: neither the container env nor the command's env carries the parent's key.
        assert "test-secret" not in json.dumps(info["Config"]["Env"] or [])
        assert "OPENAI_API_KEY" not in result["output"] and "test-secret" not in result["output"]
        # The command ran in the container, not on the host.
        assert _terminal("cat /etc/os-release | head -1", task_id)["output"].strip().startswith("PRETTY_NAME=\"Debian")
        # Only read-only binds of HERMES_HOME data may exist (failure mode 5), never a credential/regular file.
        from pathlib import Path
        for mount in info["Mounts"]:
            if mount["Type"] == "bind":
                assert mount["RW"] is False, mount
                assert not Path(mount["Source"]).is_file(), f"file bind (credential?): {mount}"
        # Review findings 3/4/5: limits present, nothing secret-like or proxy-like injected, unique sandbox id.
        assert host["PidsLimit"] and host["PidsLimit"] > 0
        # F-001: values the verify allowlists are built on.
        assert host["Privileged"] is False and host["PidMode"] in ("", "private") and host["IpcMode"] == "private"
        assert host["UsernsMode"] == "" and not host["Devices"]
        assert {c.removeprefix("CAP_") for c in host["CapAdd"]} <= {"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETUID", "SETGID"}
        image_env = json.loads(_docker("image", "inspect", TEST_IMAGE, check=True).stdout)[0]["Config"]["Env"] or []
        assert [e for e in info["Config"]["Env"] or [] if e not in image_env] == [], "backend injects no env"
        env_names = [e.partition("=")[0] for e in info["Config"]["Env"] or []]
        assert not [n for n in env_names if any(w in n.upper() for w in ("TOKEN", "KEY", "SECRET", "PASSWORD"))], env_names
        assert not [e for e in info["Config"]["Env"] or [] if "proxy" in e.lower()], info["Config"]["Env"]
        assert len(labels["dockerai.sandbox-id"]) == 32
    finally:
        lifecycle.release(task_id)
    assert _task_containers(task_id) == []
    assert _docker("ps", "-a", "-q", "--filter", f"id={cid}").stdout.strip() == "", "removed, not just stopped"
    assert get_terminal_scope() is None
    _assert_unlabeled_launchers_absent(runner.docker_calls)


def test_env_passthrough_registered_after_prepare_never_reaches_the_sandbox(runner, tracker, monkeypatch):
    # F-001: a skill loaded mid-task registers passthrough globally; the child's exec must not inject it.
    from tools.env_passthrough import clear_env_passthrough, register_env_passthrough
    monkeypatch.setenv("DOCKERAI_TEST_SECRET", "passthrough-secret")
    task_id = _new_task(tracker, "pass")
    lifecycle.prepare(SimpleNamespace(), task_id)
    try:
        register_env_passthrough(["DOCKERAI_TEST_SECRET"])
        for login_probe in ("env", "bash -lc env"):
            out = _terminal(login_probe, task_id)["output"]
            assert "DOCKERAI_TEST_SECRET" not in out and "passthrough-secret" not in out
    finally:
        clear_env_passthrough()
        lifecycle.release(task_id)
    assert _task_containers(task_id) == []


def test_registered_credential_file_is_refused_and_no_container_is_created(runner, tracker, tmp_path):
    # F-001: DockerEnvironment would bind a registered credential file; the runner refuses before `docker run`.
    from tools.container_runner.config import ContainerRunnerError
    from tools.credential_files import _registered_files_var
    cred = tmp_path / "fake-credentials.json"
    cred.write_text("{}")
    task_id = _new_task(tracker, "cred")
    token = _registered_files_var.set({"/root/.hermes/fake-credentials.json": str(cred)})
    try:
        with pytest.raises(ContainerRunnerError, match="credential file"):
            lifecycle.prepare(SimpleNamespace(), task_id)
    finally:
        _registered_files_var.reset(token)
    assert _task_containers(task_id) == [] and get_terminal_scope() is None
    assert not [c for c in runner.docker_calls if c[1:2] == ["run"]], "no container may be launched"


def test_two_tasks_get_two_containers(runner, tracker):
    # F-001: upstream shares the parent's container between subagents; here each live task has its own and
    # neither sees the other's files.
    a, b = _new_task(tracker, "a"), _new_task(tracker, "b")
    lifecycle.prepare(SimpleNamespace(), a)
    ctx_b = contextvars.copy_context()  # b's scope lives in its own context, as each child's does
    ctx_b.run(lifecycle.prepare, SimpleNamespace(), b)
    try:
        assert len(_task_containers(a)) == 1 and len(_task_containers(b)) == 1
        assert _task_containers(a) != _task_containers(b)
        _terminal("echo A > /tmp/who-a", a)
        ctx_b.run(_terminal, "echo B > /tmp/who-b", b)
        assert "B" not in _terminal("cat /tmp/who-b 2>&1 || true", a)["output"]
        assert "A" not in ctx_b.run(_terminal, "cat /tmp/who-a 2>&1 || true", b)["output"]
    finally:
        lifecycle.release(a)
        ctx_b.run(lifecycle.release, b)
    assert _task_containers(a) == [] and _task_containers(b) == []


def test_long_shared_prefix_task_ids_are_independent(runner, tracker):
    # F-001: task ids equal over >63 chars (label truncation) must still get distinct sandboxes; releasing one keeps the other.
    prefix = f"crtest-{RUN_ID}-" + "p" * 80
    a, b = f"{prefix}-a", f"{prefix}-b"
    tracker.tasks.extend([a, b])
    lifecycle.prepare(SimpleNamespace(), a)
    ctx_b = contextvars.copy_context()  # b's scope token is set and reset in its own context, so a/b can release in any order
    ctx_b.run(lifecycle.prepare, SimpleNamespace(), b)
    try:
        assert label_value(a) == label_value(b) and a != b, "premise: the truncated label collides"
        live = _docker("ps", "-q", "--filter", "label=dockerai.managed=1",
                       "--filter", f"label=dockerai.task-id={label_value(a)}").stdout.split()
        assert len(live) == 2, "both sandboxes alive and distinct"
        lifecycle.release(a)
        assert len(_docker("ps", "-q", "--filter", "label=dockerai.managed=1",
                           "--filter", f"label=dockerai.task-id={label_value(b)}").stdout.split()) == 1
    finally:
        lifecycle.release(a)
        ctx_b.run(lifecycle.release, b)
    assert get_terminal_scope() is None
    assert _docker("ps", "-a", "-q", "--filter", "label=dockerai.managed=1",
                   "--filter", f"label=dockerai.task-id={label_value(a)}").stdout.split() == []


def test_missing_image_fails_closed_without_pull(monkeypatch, runner, tracker):
    # F-001 / failure mode 3: image not local -> clear error, no container, no pull, no fallback.
    missing = "debian@sha256:" + "0" * 64
    monkeypatch.setattr(delegate_tool, "_load_config", lambda: {"container_runner": {"enabled": True, "image": missing}})
    task_id = _new_task(tracker, "noimg")
    from tools.container_runner.config import ContainerRunnerError
    with pytest.raises(ContainerRunnerError, match="not available locally"):
        lifecycle.prepare(SimpleNamespace(), task_id)
    assert _task_containers(task_id) == [] and get_terminal_scope() is None
    _assert_unlabeled_launchers_absent(runner.docker_calls)


def test_daemon_unreachable_fails_closed(monkeypatch, runner, tracker):
    # F-001 / failure mode 3: daemon down (DOCKER_HOST unreachable) -> task error, nothing created.
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:9")
    task_id = _new_task(tracker, "nodaemon")
    from tools.container_runner.config import ContainerRunnerError
    with pytest.raises(ContainerRunnerError):
        lifecycle.prepare(SimpleNamespace(), task_id)
    monkeypatch.delenv("DOCKER_HOST")
    assert _task_containers(task_id) == [] and get_terminal_scope() is None


# --- through _run_single_child: success / error / timeout / cancellation -----------------------------

class _Child:
    def __init__(self, behaviour):
        self.tool_progress_callback = None
        self._credential_pool = None
        self._delegate_saved_tool_names = []
        self._delegate_role = "leaf"
        self._delegate_depth = 1
        self._subagent_id = None
        self.model = "test-model"
        self.session_prompt_tokens = self.session_completion_tokens = 0
        self.session_estimated_cost_usd = 0.0
        self.session_cost_status = "unknown"
        self.behaviour = behaviour
        self.task_id = None
        self.seen_container = None
        self.interrupted = threading.Event()

    def run_conversation(self, **kwargs):
        self.task_id = kwargs["task_id"]
        return self.behaviour(self)

    def hard_interrupt(self, _reason=None):
        self.interrupted.set()

    def get_activity_summary(self):
        return {"api_call_count": 1}

    def close(self):
        pass


def _parent(child):
    return SimpleNamespace(session_id="parent-session", _current_task_id=None, _active_children=[child],
                           _active_children_lock=threading.Lock())


def _use_sandbox(child):
    result = _terminal("echo child-ran", child.task_id)
    assert "child-ran" in result["output"]
    [child.seen_container] = _task_containers(child.task_id)


def _ok(child):
    _use_sandbox(child)
    return {"final_response": "done", "completed": True, "interrupted": False, "api_calls": 1, "messages": []}


def _boom(child):
    _use_sandbox(child)
    raise RuntimeError("model call exploded")


def _cancelled(child):
    _use_sandbox(child)
    return {"final_response": "", "completed": False, "interrupted": True, "api_calls": 1, "messages": []}


@pytest.mark.parametrize("behaviour, status", [(_ok, "completed"), (_boom, "error"), (_cancelled, "interrupted")])
def test_child_container_is_removed_on_success_error_and_cancellation(monkeypatch, runner, tracker, behaviour, status):
    # F-001: the real _run_single_child path (seed_workspace -> conversation -> cleanup) removes the container.
    monkeypatch.setattr(delegate_tool, "_get_child_timeout", lambda: None)
    child = _Child(behaviour)
    entry = delegate_tool._run_single_child(task_index=0, goal="g", child=child, parent_agent=_parent(child))
    tracker.tasks.append(child.task_id)
    assert entry["status"] == status
    assert child.seen_container, "the container existed while the task ran"
    assert _task_containers(child.task_id) == []
    assert get_terminal_scope() is None and lifecycle._ACTIVE == {}
    _assert_unlabeled_launchers_absent(runner.docker_calls)


def test_timeout_removes_container_and_late_worker_cannot_recreate_or_reach_the_host(monkeypatch, runner, tracker, tmp_path):
    # F-001 / failure mode 1: worker alive after the timeout; its late command must not run anywhere.
    # Margins are safe: the worker blocks on events (not sleeps), so the 3s timeout always fires first and the late step only runs after released.set().
    monkeypatch.setattr(delegate_tool, "_get_child_timeout", lambda: 3)
    marker = tmp_path / "late-command-ran-on-host"
    released, late = threading.Event(), {}

    def _slow(child):
        _use_sandbox(child)
        assert child.interrupted.wait(timeout=60)
        assert released.wait(timeout=60)
        try:
            late["result"] = _terminal(f"touch {marker}", child.task_id)
        except Exception as exc:  # fail closed may surface as an exception or as an error result
            late["error"] = exc
        late["containers"] = _task_containers(child.task_id)
        return {"final_response": "", "completed": False, "interrupted": True, "api_calls": 1, "messages": []}

    child = _Child(_slow)
    entry = delegate_tool._run_single_child(task_index=0, goal="g", child=child, parent_agent=_parent(child))
    tracker.tasks.append(child.task_id)
    assert entry["status"] == "timeout"
    assert _task_containers(child.task_id) == [], "sandbox removed at timeout although the worker is alive"
    released.set()
    for _ in range(200):
        if "containers" in late:
            break
        threading.Event().wait(0.1)
    assert late.get("containers") == [], "late worker recreated a container"
    assert not marker.exists(), "late command ran on the host"
    refused = "error" in late or (late["result"].get("exit_code") not in (0, None)) or late["result"].get("error")
    assert refused, late


def test_never_started_child_leaves_nothing(runner, tracker):
    # F-001 / failure mode 2: _release_unstarted_child never reaches the runner; nothing exists afterwards.
    from tools.delegate_tool_dispatch import _release_unstarted_child
    child = SimpleNamespace(close=lambda: None)
    _release_unstarted_child(SimpleNamespace(parent_agent=_parent(child)), child)
    assert lifecycle._ACTIVE == {}
    assert _docker("ps", "-a", "-q", "--filter", "label=dockerai.managed=1",
                   "--filter", f"label=dockerai.task-id=crtest-{RUN_ID}").stdout.strip() == ""


# --- runtime probe: exec, named volume with subpath, read-only, no network ---------------------------

_RUNTIME_CANDIDATES = ["runc", "runsc", "kata"]


def _registered_runtimes() -> set[str]:
    try:
        out = _docker("info", "--format", "{{json .Runtimes}}", timeout=15).stdout
        return set(json.loads(out))
    except (OSError, subprocess.SubprocessError, ValueError):
        return set()


@pytest.mark.parametrize("runtime", _RUNTIME_CANDIDATES)
def test_runtime_probe_exec_volume_subpath_readonly_and_no_network(docker_ready, tracker, runtime):
    # F-001/F-006/F-010 groundwork: what a runtime must support for the runner's containers.
    if runtime not in _registered_runtimes():
        pytest.skip(f"runtime {runtime!r} is not registered in this daemon (docker info)")
    label = ["--label", "dockerai.managed=1", "--label", f"dockerai.test={RUN_ID}"]
    volume = f"crtest-{RUN_ID}-{runtime}-vol"
    name = f"crtest-{RUN_ID}-{runtime}"
    tracker.volumes.append(volume)
    tracker.containers.append(name)
    _docker("volume", "create", *label, volume, check=True)
    seeder = f"{name}-seed"
    tracker.containers.append(seeder)
    _docker("run", "--name", seeder, *label, "--network", "none", "--pull", "never", "--runtime", runtime,
            "-v", f"{volume}:/v", TEST_IMAGE, "bash", "-c",
            "mkdir -p /v/t1/input /v/t1/output /v/t2/output && echo seed > /v/t1/input/seed.txt"
            " && echo other-task > /v/t2/output/other.txt", check=True)
    _docker("rm", "-f", seeder)
    _docker("run", "-d", "--init", "--name", name, *label, "--pull", "never", "--runtime", runtime,
            "--read-only", "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--mount", f"type=volume,src={volume},dst=/input,volume-subpath=t1/input,readonly",
            "--mount", f"type=volume,src={volume},dst=/output,volume-subpath=t1/output",
            TEST_IMAGE, "sleep", "infinity", check=True)

    def sh(script: str) -> subprocess.CompletedProcess:
        return _docker("exec", name, "bash", "-c", script)

    assert sh("cat /input/seed.txt").stdout.strip() == "seed"
    assert sh("touch /input/x").returncode != 0, "/input must be read-only"
    assert sh("echo out > /output/y && cat /output/y").stdout.strip() == "out"
    assert sh("touch /rootfs-write").returncode != 0, "rootfs must be read-only"
    assert sh("ls /sys/class/net").stdout.split() == ["lo"], "network none"
    # Another task's subpath of the same volume is not reachable from this sandbox.
    assert sh("grep -rs other-task /input /output; true").stdout == ""
    assert sh("test -e /t2 || test -e /input/../t2 || test -e /output/../t2").returncode != 0
    info = _inspect(name)
    assert info["HostConfig"]["Runtime"] == runtime
    assert info["HostConfig"]["ReadonlyRootfs"] is True and info["HostConfig"]["NetworkMode"] == "none"
    _docker("rm", "-f", name)
    assert _docker("ps", "-a", "-q", "--filter", f"label=dockerai.test={RUN_ID}").stdout.strip() == ""
