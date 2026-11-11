"""F-001: container runner prototype, logic tests (no Docker daemon; docker calls are doubles)."""

from __future__ import annotations

import json
import subprocess
import threading
from types import SimpleNamespace

import pytest

from tools import delegate_tool
from tools.container_runner import config as cr_config
from tools.container_runner import lifecycle, verify
from tools.container_runner.config import ContainerRunnerError
from tools.environments import docker as docker_env
from tools.terminal_scope import (
    TerminalPolicyRefusal, TerminalPolicyUnavailable, get_terminal_scope, reset_terminal_scope,
    set_terminal_scope, terminal_env,
)

DIGEST_IMAGE = "debian@sha256:" + "ab" * 32
_REAL_PROXY_CHECK = verify.require_no_egress_proxy


def _set_cfg(monkeypatch, section):
    monkeypatch.setattr(delegate_tool, "_load_config", lambda: {"container_runner": section} if section is not None else {})


@pytest.fixture
def enabled(monkeypatch):
    _set_cfg(monkeypatch, {"enabled": True, "image": DIGEST_IMAGE})
    monkeypatch.setattr(delegate_tool, "_get_worktree_isolation", lambda: False)
    monkeypatch.setattr("tools.delegate_tool_config._get_worktree_isolation", lambda: False)


def _fake_docker_env():
    """A DockerEnvironment without a container: enough for the passthrough resolver and init-args logic."""
    env = object.__new__(docker_env.DockerEnvironment)
    env._env, env._forward_env, env._init_env_args = {}, [], []
    env._init_env_values, env._init_unset_passthrough_names = {}, ()
    return env


@pytest.fixture
def backend(monkeypatch):
    """Doubles for everything that would talk to Docker; records what the runner asked of upstream."""
    calls = SimpleNamespace(cleanup=[], ensure=[], sweep=[], verify=[], ensure_result=_fake_docker_env())
    monkeypatch.setattr(lifecycle, "_require_local_image", lambda image: None)
    monkeypatch.setattr(lifecycle, "_remove_labeled", lambda sandbox: calls.sweep.append(sandbox.task_id))
    monkeypatch.setattr(lifecycle, "_verify_sandbox", lambda sandbox, image: calls.verify.append(sandbox.sandbox_id))
    monkeypatch.setattr(verify, "require_no_egress_proxy", lambda: None)
    import tools.terminal_tool_lifecycle as tl

    def _ensure(task_id=None):
        calls.ensure.append(task_id)
        return calls.ensure_result

    monkeypatch.setattr(tl, "ensure_task_env", _ensure)
    monkeypatch.setattr(tl, "cleanup_vm", lambda key, force_remove=False: calls.cleanup.append((key, force_remove)))
    yield calls
    assert lifecycle._ACTIVE == {}, "a sandbox record leaked out of the test"
    assert get_terminal_scope() is None, "a terminal scope leaked out of the test"


def _child(**attrs):
    return SimpleNamespace(**attrs)


def _overrides(task_id):
    from tools.terminal_tool import resolve_task_overrides
    return resolve_task_overrides(task_id)


# --- flag off: identical to upstream ------------------------------------------------------------------

@pytest.mark.parametrize("section", [None, {}, {"enabled": False, "image": DIGEST_IMAGE}, {"image": DIGEST_IMAGE}])
def test_flag_off_hooks_are_inert_and_flow_matches_upstream(monkeypatch, section):
    # F-001: with the flag absent/false the two hooks add no override, no scope and no teardown call.
    _set_cfg(monkeypatch, section)
    spies = []
    import tools.terminal_scope as scope_mod
    from tools import terminal_tool
    import tools.terminal_tool_lifecycle as tl
    monkeypatch.setattr(terminal_tool, "register_task_env_overrides", lambda *a, **k: spies.append("overrides"))
    monkeypatch.setattr(scope_mod, "set_terminal_scope", lambda *a, **k: spies.append("scope"))
    monkeypatch.setattr(tl, "cleanup_vm", lambda *a, **k: spies.append("cleanup_vm"))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: spies.append("subprocess"))

    from tools.delegate_tool_child_run import _ChildRun
    child = _child()
    parent = SimpleNamespace(_current_task_id="parent-task", _active_children=[child],
                             _active_children_lock=threading.Lock())
    run = _ChildRun(child, parent, 0, "goal", None, None, heartbeat=SimpleNamespace(stop=lambda: None))
    run.seed_workspace()
    # Upstream seeding still happens: the child follows the parent's container.
    assert terminal_tool._container_aliases[run.child_task_id] == "parent-task"
    assert get_terminal_scope() is None
    run.cleanup(heartbeat=run.heartbeat, child_pool=None, leased_cred_id=None, close_deferred=False)

    assert spies == []
    assert lifecycle._ACTIVE == {}
    terminal_tool._container_aliases.pop(run.child_task_id, None)


# --- configuration: fail closed -----------------------------------------------------------------------

@pytest.mark.parametrize("image", [
    "", "   ", None, 42, "debian", "debian:latest", "debian@sha256:abc", "debian@sha256:" + "g" * 64,
    "debian@sha256:" + "AB" * 32, "debian@sha256:" + "ab" * 32 + " --privileged", "@sha256:" + "ab" * 32,
])
def test_image_without_digest_fails_closed_and_registers_nothing(monkeypatch, backend, image):
    # F-001: the image must be name@sha256:<64 hex>; any other value stops the task before anything exists.
    _set_cfg(monkeypatch, {"enabled": True, "image": image})
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("docker must not be called"))
    with pytest.raises(ContainerRunnerError):
        lifecycle.prepare(_child(), "child-1")
    assert backend.ensure == [] and backend.cleanup == []
    assert get_terminal_scope() is None
    assert _overrides("child-1") == {}


def test_image_missing_from_config_fails_closed(monkeypatch, backend):
    # F-001: enabled without an image is an error, not a fallback to the parent's image.
    _set_cfg(monkeypatch, {"enabled": True})
    with pytest.raises(ContainerRunnerError, match="image is required"):
        lifecycle.prepare(_child(), "child-1")


def test_enabled_flag_parsing(monkeypatch):
    # F-001: only truthy values enable; a malformed section means off.
    for section, expected in (({"enabled": True}, True), ({"enabled": "true"}, True), ({"enabled": "no"}, False),
                              ({}, False), ("nonsense", False), (None, False)):
        _set_cfg(monkeypatch, section)
        assert cr_config.is_enabled() is expected


def test_routed_profile_child_is_refused(monkeypatch, enabled, backend, tmp_path):
    # F-001: child_profile_scope would replace our scope with the routed profile's policy -> refuse.
    other = tmp_path / "other-profile"
    other.mkdir()
    with pytest.raises(ContainerRunnerError, match="profile-routed"):
        lifecycle.prepare(_child(_delegate_profile_home=str(other)), "child-1")
    assert backend.ensure == []


def test_worktree_isolation_is_refused(monkeypatch, enabled, backend):
    # F-001: a host git worktree makes no sense for a sandboxed child.
    monkeypatch.setattr("tools.delegate_tool_config._get_worktree_isolation", lambda: True)
    with pytest.raises(ContainerRunnerError, match="worktree_isolation"):
        lifecycle.prepare(_child(), "child-1")


def test_refusal_scope_of_parent_fails_closed(enabled, backend):
    # F-001: an unresolvable parent policy is respected: no sandbox, no fallback to ambient env.
    token = set_terminal_scope(TerminalPolicyRefusal("profile .env unreadable"))
    try:
        with pytest.raises(ContainerRunnerError, match="unreadable"):
            lifecycle.prepare(_child(), "child-1")
        assert isinstance(get_terminal_scope(), TerminalPolicyRefusal)
    finally:
        reset_terminal_scope(token)
    assert backend.ensure == []


def test_image_not_local_fails_before_creating_anything(monkeypatch, enabled):
    # F-001: no pull, no fallback: a missing image is a clear error and leaves no state.
    monkeypatch.setattr(lifecycle, "_docker_run", lambda docker, argv: subprocess.CompletedProcess(
        argv, 1, stdout="", stderr="Error: No such image"))
    monkeypatch.setattr(lifecycle, "_docker", lambda: "docker")
    with pytest.raises(ContainerRunnerError, match="not available locally"):
        lifecycle.prepare(_child(), "child-1")
    assert lifecycle._ACTIVE == {} and get_terminal_scope() is None and _overrides("child-1") == {}


def test_container_creation_failure_rolls_back_and_does_not_fall_back(enabled, backend):
    # F-001: ensure_task_env returns None when the daemon/image fails: the task fails, state is rolled back.
    backend.ensure_result = None
    with pytest.raises(ContainerRunnerError, match="could not create"):
        lifecycle.prepare(_child(), "child-1")
    assert backend.cleanup  # rollback went through release()
    assert get_terminal_scope() is None
    assert _overrides("child-1") == {}


# --- flag on: override, scope, docker run argv --------------------------------------------------------

def test_prepare_registers_override_scope_and_own_container_key(enabled, backend):
    # F-001: image override gives the child a key of its own (not the parent's), under a docker/no-network scope.
    from tools.terminal_tool import _resolve_container_task_id, register_container_alias
    register_container_alias("child-1", "parent-1")
    lifecycle.prepare(_child(), "child-1")
    try:
        assert _overrides("child-1") == {"docker_image": DIGEST_IMAGE, "cwd": "/root"}
        assert _resolve_container_task_id("child-1") == "child-1" != _resolve_container_task_id("parent-1")
        scope = get_terminal_scope()
        assert terminal_env("TERMINAL_ENV") == "docker"
        assert terminal_env("TERMINAL_DOCKER_IMAGE") == DIGEST_IMAGE
        assert terminal_env("TERMINAL_DOCKER_NETWORK") == "false"
        assert terminal_env("TERMINAL_DOCKER_ORPHAN_REAPER") == "false"
        assert terminal_env("TERMINAL_CONTAINER_PERSISTENT") == "false"
        assert backend.ensure == ["child-1"]
        assert scope is lifecycle._ACTIVE["child-1"].scope
    finally:
        lifecycle.release("child-1")
    assert backend.cleanup == [("child-1", True)]
    assert backend.sweep == ["child-1"]


def test_prepare_is_idempotent(enabled, backend):
    # F-001: a second prepare for the same task changes nothing.
    lifecycle.prepare(_child(), "child-1")
    try:
        first = get_terminal_scope()
        lifecycle.prepare(_child(), "child-1")
        assert get_terminal_scope() is first and backend.ensure == ["child-1"]
    finally:
        lifecycle.release("child-1")


def test_docker_run_argv_is_hardened_and_secret_free(monkeypatch, enabled, backend):
    # F-001: the real DockerEnvironment, driven by the child's scope, builds the expected `docker run`.
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret")
    monkeypatch.setenv("TERMINAL_DOCKER_FORWARD_ENV", json.dumps(["OPENAI_API_KEY"]))  # parent policy: forwards a key
    monkeypatch.setenv("TERMINAL_DOCKER_VOLUMES", json.dumps(["/etc:/host-etc"]))
    monkeypatch.setenv("TERMINAL_DOCKER_ENV", json.dumps({"X": "test-secret"}))
    calls = []
    monkeypatch.setattr(docker_env, "_cgroup_limits_ok", True)  # the probe is a docker call of its own; covered in the integration lane

    def _run(cmd, **kwargs):
        calls.append((list(cmd), kwargs))
        out = "fake-container-id\n" if cmd[1:2] == ["run"] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    monkeypatch.setattr(docker_env.subprocess, "run", _run)
    monkeypatch.setattr(docker_env.DockerEnvironment, "init_session", lambda self: None)
    monkeypatch.setattr(docker_env, "reclaim_sandbox_files", lambda *a, **k: None)
    lifecycle.prepare(_child(), "child-1")
    try:
        from tools.terminal_tool import _get_env_config
        from tools.terminal_tool_lifecycle import _create_configured_env
        config = _get_env_config()
        _create_configured_env(config, "docker", image=DIGEST_IMAGE, cwd="/root", timeout=60, task_id="child-1",
                               host_cwd=None)
    finally:
        lifecycle.release("child-1")
    run_cmds = [c for c, _ in calls if c[1:3] == ["run", "-d"]]
    assert len(run_cmds) == 1
    argv = run_cmds[0]
    assert argv[argv.index("--name") + 1].startswith("hermes-")
    assert DIGEST_IMAGE in argv and argv.index(DIGEST_IMAGE) > argv.index("--read-only")
    assert argv.count("--network=none") == 1
    assert "--read-only" in argv and "--pull=never" in argv
    assert "--init" in argv and "--cap-drop" in argv and "no-new-privileges" in argv
    labels = [argv[i + 1] for i, a in enumerate(argv) if a == "--label"]
    for expected in ("dockerai.managed=1", "dockerai.kind=subagent", "dockerai.task-id=child-1"):
        assert expected in labels
    assert any(label.startswith("dockerai.agent=") for label in labels)
    assert "-e" not in argv, "no env forwarding"
    # Open finding (F-001 report, point 5): upstream always adds read-only binds of HERMES_HOME data
    # (skills, caches, images, attachments); no TERMINAL_* key switches them off. Nothing else may be bound.
    binds = [argv[i + 1] for i, a in enumerate(argv) if a == "-v"]
    assert binds and all(b.endswith(":ro") and ":/root/.hermes/" in b for b in binds), binds
    assert "test-secret" not in " ".join(argv) and "/host-etc" not in " ".join(argv)
    assert all((kw.get("env") is None) for c, kw in calls if c[1:2] == ["run"])


# --- release on every path ----------------------------------------------------------------------------

class _Child:
    """Child double whose conversation behaviour is injected; records the task id it ran under."""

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


def _ok(_child):
    return {"final_response": "done", "completed": True, "interrupted": False, "api_calls": 1, "messages": []}


def _boom(_child):
    raise RuntimeError("model call exploded")


def _interrupted(_child):
    return {"final_response": "", "completed": False, "interrupted": True, "api_calls": 1, "messages": []}


@pytest.mark.parametrize("behaviour, status", [(_ok, "completed"), (_boom, "error"), (_interrupted, "interrupted")])
def test_release_runs_on_success_error_and_interruption(monkeypatch, enabled, backend, behaviour, status):
    # F-001: container destroyed with force_remove on every non-timeout path; parent's scope restored.
    monkeypatch.setattr(delegate_tool, "_get_child_timeout", lambda: None)
    child = _Child(behaviour)
    entry = delegate_tool._run_single_child(task_index=0, goal="g", child=child, parent_agent=_parent(child))
    assert entry["status"] == status
    assert backend.ensure == [child.task_id]
    assert backend.cleanup == [(child.task_id, True)]
    assert backend.sweep == [child.task_id]
    assert _overrides(child.task_id) == {}


def test_prepare_failure_fails_the_task_with_a_clear_error(monkeypatch, enabled, backend):
    # F-001: creation failure inside the child lifecycle -> task error, conversation never starts.
    monkeypatch.setattr(delegate_tool, "_get_child_timeout", lambda: None)
    backend.ensure_result = None
    child = _Child(_ok)
    entry = delegate_tool._run_single_child(task_index=0, goal="g", child=child, parent_agent=_parent(child))
    assert entry["status"] == "error" and "could not create the sandbox container" in entry["error"]
    assert child.task_id is None


def test_release_after_timeout_destroys_sandbox_and_poisons_late_worker(monkeypatch, enabled, backend):
    # F-001: close_deferred timeout: container removed, worker cannot plan a new sandbox or reach the parent's.
    monkeypatch.setattr(delegate_tool, "_get_child_timeout", lambda: 0.5)
    release_ok, observed = threading.Event(), {}

    def _slow(child):
        assert terminal_env("TERMINAL_ENV") == "docker"  # worker sees the child's scope while alive
        assert child.interrupted.wait(timeout=30)
        assert release_ok.wait(timeout=30)
        try:
            terminal_env("TERMINAL_ENV")
        except TerminalPolicyUnavailable as exc:
            observed["late"] = exc
        from tools.terminal_tool import _get_env_config
        try:
            _get_env_config()
        except TerminalPolicyUnavailable as exc:
            observed["late_config"] = exc
        return _interrupted(child)

    child = _Child(_slow)
    from tools.daemon_pool import DaemonThreadPoolExecutor
    submit = DaemonThreadPoolExecutor.submit

    def submit_started(executor, *a, **k):
        future = submit(executor, *a, **k)
        deadline = threading.Event()
        while child.task_id is None and not deadline.wait(0.01):
            pass
        return future

    monkeypatch.setattr(DaemonThreadPoolExecutor, "submit", submit_started)
    entry = delegate_tool._run_single_child(task_index=0, goal="g", child=child, parent_agent=_parent(child))
    assert entry["status"] == "timeout"
    assert backend.cleanup == [(child.task_id, True)], "sandbox destroyed even though the worker is still alive"
    assert lifecycle._ACTIVE == {} and get_terminal_scope() is None
    release_ok.set()
    for _ in range(300):
        if "late_config" in observed:
            break
        threading.Event().wait(0.05)
    assert "released" in str(observed["late"]) and "late_config" in observed


def test_release_is_idempotent_and_ignores_unknown_tasks(enabled, backend):
    # F-001: second release / release of a never-prepared child (e.g. _release_unstarted_child) is a no-op.
    lifecycle.release("never-prepared")
    lifecycle.prepare(_child(), "child-1")
    lifecycle.release("child-1")
    lifecycle.release("child-1", close_deferred=True)
    assert backend.cleanup == [("child-1", True)]


def test_unstarted_child_registers_nothing(enabled, backend):
    # F-001: upstream's teardown for a child that never ran touches neither prepare nor release.
    from tools.delegate_tool_dispatch import _release_unstarted_child
    child = _child(close=lambda: None)
    parent = _parent(child)
    _release_unstarted_child(SimpleNamespace(parent_agent=parent), child)
    assert lifecycle._ACTIVE == {} and backend.ensure == [] and backend.cleanup == []


def test_release_survives_failing_steps_and_still_restores_everything(monkeypatch, enabled, backend):
    # F-001: a failing teardown is logged, never raised, and the remaining steps still run.
    import tools.terminal_tool_lifecycle as tl
    monkeypatch.setattr(tl, "cleanup_vm", lambda *a, **k: (_ for _ in ()).throw(OSError("docker gone")))
    lifecycle.prepare(_child(), "child-1")
    lifecycle.release("child-1")
    assert backend.sweep == ["child-1"]
    assert get_terminal_scope() is None and _overrides("child-1") == {}


def test_child_scope_close_blocks_every_read():
    # F-001: poisoned scope: terminal_env cannot be answered, so nothing can be planned from it.
    from tools.container_runner.policy import ChildScope
    scope = ChildScope({"TERMINAL_ENV": "docker"})
    token = set_terminal_scope(scope)
    try:
        assert terminal_env("TERMINAL_ENV") == "docker"
        scope.close()
        with pytest.raises(TerminalPolicyUnavailable):
            terminal_env("TERMINAL_ENV")
        with pytest.raises(TerminalPolicyUnavailable):
            scope["TERMINAL_ENV"]
    finally:
        reset_terminal_scope(token)


def _sandbox(task_id, sandbox_id):
    return lifecycle._Sandbox(task_id, None, None, sandbox_id)


def test_sweep_removes_only_labeled_containers(monkeypatch):
    # F-001: the verification step filters on dockerai.managed=1 AND this sandbox's unique id, and retries a bounded number of times.
    seen = []
    listing = iter(["abc def\n", ""])

    def _fake(docker, argv):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=next(listing) if argv[0] == "ps" else "", stderr="")

    monkeypatch.setattr(lifecycle, "_docker_run", _fake)
    monkeypatch.setattr(lifecycle, "_docker", lambda: "docker")
    lifecycle._remove_labeled(_sandbox("child-1", "sid1"))
    ps = seen[0]
    assert "label=dockerai.managed=1" in ps and "label=dockerai.sandbox-id=sid1" in ps
    assert seen[1] == ["rm", "-f", "abc", "def"]


def test_sweep_reports_a_container_that_will_not_die(monkeypatch):
    # F-001: a survivor after the bounded attempts is an error, not silence.
    monkeypatch.setattr(lifecycle, "_docker", lambda: "docker")
    monkeypatch.setattr(lifecycle, "_docker_run", lambda d, argv: subprocess.CompletedProcess(
        argv, 0, stdout="abc\n" if argv[0] == "ps" else "", stderr=""))
    with pytest.raises(ContainerRunnerError, match="survived"):
        lifecycle._remove_labeled(_sandbox("child-1", "sid1"))


# --- security review findings -------------------------------------------------------------------------

def _fake_credentials(tmp_path):
    from tools.credential_files import _registered_files_var
    cred = tmp_path / "token.json"
    cred.write_text("{}")
    return _registered_files_var.set({"/root/.hermes/token.json": str(cred)})


def test_registered_credential_file_is_refused_before_anything_is_created(monkeypatch, enabled, backend, tmp_path):
    # F-001: DockerEnvironment always binds credential files; a registered one makes prepare fail closed.
    from tools.credential_files import _registered_files_var
    token = _fake_credentials(tmp_path)
    try:
        with pytest.raises(ContainerRunnerError, match="credential file"):
            lifecycle.prepare(_child(), "child-1")
    finally:
        _registered_files_var.reset(token)
    assert backend.ensure == [] and backend.cleanup == [] and _overrides("child-1") == {}


def test_egress_proxy_enabled_is_refused(monkeypatch, enabled, backend):
    # F-001: proxy.enabled makes upstream inject proxy tokens as -e; fail closed.
    monkeypatch.setattr(verify, "require_no_egress_proxy", _REAL_PROXY_CHECK)
    monkeypatch.setattr("hermes_cli.config.load_config", lambda: {"proxy": {"enabled": True}})
    with pytest.raises(ContainerRunnerError, match="proxy.enabled"):
        lifecycle.prepare(_child(), "child-1")
    assert backend.ensure == []


def test_snap_compat_is_forced_off_even_if_the_parent_sets_it(monkeypatch):
    # F-001: TERMINAL_DOCKER_SNAP_COMPAT=true would drop --init and no-new-privileges.
    from tools.container_runner.policy import build_child_scope
    monkeypatch.setenv("TERMINAL_DOCKER_SNAP_COMPAT", "true")
    scope = build_child_scope(DIGEST_IMAGE, "t", "agent", "sid")
    assert scope["TERMINAL_DOCKER_SNAP_COMPAT"] == "false"


def test_child_scope_inherits_only_allowlisted_limits(monkeypatch):
    # F-001: the parent's mounts, env forwarding, extra args and unknown keys are not inherited.
    from tools.container_runner.policy import build_child_scope
    parent = {"TERMINAL_CONTAINER_MEMORY": "2048", "TERMINAL_TIMEOUT": "99", "TERMINAL_DOCKER_VOLUMES": '["/etc:/x"]',
              "TERMINAL_DOCKER_FORWARD_ENV": '["OPENAI_API_KEY"]', "TERMINAL_SSH_KEY": "k", "TERMINAL_FUTURE": "1",
              "TERMINAL_DOCKER_EXTRA_ARGS": '["--privileged"]', "TERMINAL_DOCKER_NETWORK": "true"}
    token = set_terminal_scope(parent)
    try:
        scope = build_child_scope(DIGEST_IMAGE, "t", "agent", "sid")
    finally:
        reset_terminal_scope(token)
    assert scope["TERMINAL_CONTAINER_MEMORY"] == "2048" and scope["TERMINAL_TIMEOUT"] == "99"
    assert "TERMINAL_SSH_KEY" not in scope and "TERMINAL_FUTURE" not in scope
    assert scope["TERMINAL_DOCKER_VOLUMES"] == "[]" and scope["TERMINAL_DOCKER_FORWARD_ENV"] == "[]"
    assert scope["TERMINAL_DOCKER_NETWORK"] == "false"
    assert "--privileged" not in scope["TERMINAL_DOCKER_EXTRA_ARGS"]
    assert "dockerai.sandbox-id=sid" in scope["TERMINAL_DOCKER_EXTRA_ARGS"]


def _good_inspect(**overrides):
    info = {"Config": {"Image": DIGEST_IMAGE, "Env": ["PATH=/bin"]},
            "HostConfig": {"CapDrop": ["ALL"], "CapAdd": ["CAP_CHOWN", "CAP_DAC_OVERRIDE", "CAP_FOWNER", "CAP_SETGID"],
                           "Privileged": False, "SecurityOpt": ["no-new-privileges"], "PidsLimit": 256,
                           "NetworkMode": "none", "ReadonlyRootfs": True, "Init": True, "PidMode": "",
                           "IpcMode": "private", "UsernsMode": "", "Devices": []},
            "Mounts": []}
    for path, value in overrides.items():
        section, _, key = path.partition(".")
        if key:
            info[section][key] = value
        else:
            info[section] = value
    return info


def _fake_docker(monkeypatch, info, image_env=("PATH=/bin",), ps="cid123456789\n"):
    def _fake(docker, argv):
        if argv[0] == "ps":
            return subprocess.CompletedProcess(argv, 0, stdout=ps, stderr="")
        if argv[:2] == ["image", "inspect"]:
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps([{"Config": {"Env": list(image_env)}}]),
                                               stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps([info]), stderr="")

    monkeypatch.setattr(lifecycle, "_docker_run", _fake)
    monkeypatch.setattr(lifecycle, "_docker", lambda: "docker")


def _verify():
    lifecycle._verify_sandbox(_sandbox("child-1", "sid1"), DIGEST_IMAGE)


def test_verification_accepts_a_fully_hardened_container(monkeypatch):
    # F-001: baseline for the failing cases below.
    _fake_docker(monkeypatch, _good_inspect())
    _verify()


@pytest.mark.parametrize("override, message", [
    ({"HostConfig.CapDrop": []}, "CapDrop"),
    ({"HostConfig.SecurityOpt": []}, "no-new-privileges"),
    ({"HostConfig.PidsLimit": 0}, "PidsLimit"),
    ({"HostConfig.PidsLimit": None}, "PidsLimit"),
    ({"HostConfig.NetworkMode": "bridge"}, "NetworkMode"),
    ({"HostConfig.ReadonlyRootfs": False}, "read-only"),
    ({"HostConfig.Init": False}, "init"),
    ({"Config.Image": "debian@sha256:" + "cd" * 32}, "image is not"),
    ({"Config.Env": ["PATH=/bin", "HTTPS_PROXY=http://x"]}, "HTTPS_PROXY"),
    ({"Config.Env": ["PATH=/bin", "OPENAI_API_KEY=x"]}, "OPENAI_API_KEY"),
    # F-001: allowlists, not blocklists.
    ({"Config.Env": ["PATH=/bin", "FOO=bar"]}, "injected env FOO"),
    ({"HostConfig.Privileged": True}, "privileged"),
    ({"HostConfig.Privileged": None}, "privileged"),
    ({"HostConfig.CapAdd": ["CAP_SYS_ADMIN"]}, "CapAdd"),
    ({"HostConfig.CapAdd": ["NET_ADMIN", "CHOWN"]}, "CapAdd"),
    ({"HostConfig.PidMode": "host"}, "PidMode"),
    ({"HostConfig.PidMode": "container:abc"}, "PidMode"),
    ({"HostConfig.IpcMode": "host"}, "IpcMode"),
    ({"HostConfig.IpcMode": "container:abc"}, "IpcMode"),
    ({"HostConfig.UsernsMode": "host"}, "UsernsMode"),
    ({"HostConfig.Devices": [{"PathOnHost": "/dev/kmsg"}]}, "devices"),
    ({"HostConfig.SecurityOpt": ["no-new-privileges", "seccomp=unconfined"]}, "unconfined"),
    ({"HostConfig.SecurityOpt": ["no-new-privileges", "apparmor=unconfined"]}, "unconfined"),
    ({"HostConfig.SecurityOpt": ["no-new-privileges", "systempaths=unconfined"]}, "unconfined"),
    ({"HostConfig.Sysctls": {"net.ipv4.ip_forward": "1"}}, "sysctls"),
])
def test_verification_fails_closed_for_each_missing_hardening(monkeypatch, override, message):
    # F-001: upstream silently drops hardening (cgroup probe, snap compat, egress env); the live container decides.
    _fake_docker(monkeypatch, _good_inspect(**override))
    with pytest.raises(ContainerRunnerError, match=message):
        _verify()


def test_verification_ignores_secret_looking_env_that_comes_from_the_image(monkeypatch):
    # F-001: e.g. python images carry GPG_KEY; only variables injected beyond the image count.
    _fake_docker(monkeypatch, _good_inspect(**{"Config.Env": ["PATH=/bin", "GPG_KEY=abc"]}),
                 image_env=("PATH=/bin", "GPG_KEY=abc"))
    _verify()


def test_verification_accepts_cap_add_without_prefix_and_namespace_modes(monkeypatch):
    # F-001: Docker reports CAP_X; the allowlist normalizes with or without the prefix, and PidMode/IpcMode accept private/none.
    _fake_docker(monkeypatch, _good_inspect(**{"HostConfig.CapAdd": ["chown", "CAP_SETUID"],
                                               "HostConfig.PidMode": "private", "HostConfig.IpcMode": "none"}))
    _verify()


def _bind(source, dest="/root/.hermes/skills", rw=False, kind="bind"):
    return {"Type": kind, "Source": str(source), "Destination": dest, "RW": rw}


def test_verification_rejects_file_and_credential_binds(monkeypatch, tmp_path):
    # F-001: no bind may point at a registered credential file or at any regular file.
    from hermes_constants import get_hermes_home
    cred = get_hermes_home() / "token.json"
    cred.parent.mkdir(parents=True, exist_ok=True)
    cred.write_text("{}")
    _fake_docker(monkeypatch, _good_inspect(Mounts=[_bind(cred, "/root/.hermes/token.json")]))
    with pytest.raises(ContainerRunnerError, match="file bind mount"):
        _verify()
    skills = get_hermes_home() / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    _fake_docker(monkeypatch, _good_inspect(Mounts=[_bind(skills), {"Type": "tmpfs", "Destination": "/tmp"}]))
    _verify()  # read-only skills/cache directories under HERMES_HOME are upstream's and stay allowed


def test_verification_mounts_are_an_allowlist(monkeypatch, tmp_path):
    # F-001: volumes, writable binds, binds outside HERMES_HOME, other destinations and docker.sock all fail.
    from hermes_constants import get_hermes_home
    skills = get_hermes_home() / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    sock_dir = get_hermes_home() / "docker.sock"
    sock_dir.mkdir(exist_ok=True)
    cases = [
        (_bind("/var/lib/docker/volumes/v/_data", kind="volume"), "volume mount"),
        (_bind(skills, rw=True), "writable"),
        ({"Type": "bind", "Source": str(skills), "Destination": "/root/.hermes/skills"}, "writable"),
        (_bind(outside), "outside HERMES_HOME"),
        (_bind(skills, "/etc"), "not among upstream"),
        (_bind(get_hermes_home(), "/root/.hermes/skills"), "not among upstream"),  # whole home at an allowed path
        (_bind(sock_dir, "/root/.hermes/skills"), "docker socket"),
        (_bind("/var/run/docker.sock", "/var/run/docker.sock"), "docker socket"),
    ]
    for mount, message in cases:
        _fake_docker(monkeypatch, _good_inspect(Mounts=[mount]))
        with pytest.raises(ContainerRunnerError, match=message):
            _verify()


def test_verification_requires_exactly_one_container(monkeypatch):
    # F-001: located by dockerai.managed=1 + sandbox id; zero or several is a failure.
    for ps in ("", "a\nb\n"):
        _fake_docker(monkeypatch, _good_inspect(), ps=ps)
        with pytest.raises(ContainerRunnerError, match="exactly one"):
            _verify()


def test_prepare_rolls_back_when_verification_fails(monkeypatch, enabled, backend):
    # F-001: a failed verification releases the container and leaves no state.
    def _fail(sandbox, image):
        raise ContainerRunnerError("not hardened")

    monkeypatch.setattr(lifecycle, "_verify_sandbox", _fail)
    with pytest.raises(ContainerRunnerError, match="not hardened"):
        lifecycle.prepare(_child(), "child-1")
    assert backend.cleanup == [("child-1", True)] and backend.sweep == ["child-1"]
    assert get_terminal_scope() is None and _overrides("child-1") == {}


def test_tasks_with_a_shared_label_prefix_get_distinct_sandbox_ids(enabled, backend):
    # F-001: dockerai.task-id is truncated to 63 chars, so the sweep keys on a unique sandbox id instead.
    long_prefix = "t" * 70
    lifecycle.prepare(_child(), long_prefix + "-a")
    lifecycle.prepare(_child(), long_prefix + "-b")
    try:
        a, b = (lifecycle._ACTIVE[long_prefix + s] for s in ("-a", "-b"))
        assert a.sandbox_id != b.sandbox_id
        from tools.container_runner.policy import label_value
        assert label_value(long_prefix + "-a") == label_value(long_prefix + "-b")
    finally:
        lifecycle.release(long_prefix + "-b")  # scope tokens nest: LIFO
        lifecycle.release(long_prefix + "-a")


# --- env passthrough (F-001) --------------------------------------------------------------------------

def test_registered_env_passthrough_is_refused_before_anything_is_created(enabled, backend):
    # F-001: skill / terminal.env_passthrough names would be injected with `-e` on every exec; fail closed.
    from tools.env_passthrough import clear_env_passthrough, register_env_passthrough
    register_env_passthrough(["DOCKERAI_TEST_SECRET"])
    try:
        with pytest.raises(ContainerRunnerError, match="passthrough"):
            lifecycle.prepare(_child(), "child-1")
    finally:
        clear_env_passthrough()
    assert backend.ensure == [] and backend.cleanup == [] and _overrides("child-1") == {}


def test_passthrough_resolver_of_the_instance_is_empty_even_if_registered_later(monkeypatch, enabled, backend):
    # F-001: a skill loaded mid-task registers passthrough in a process-global set; the instance ignores it.
    from tools.env_passthrough import clear_env_passthrough, register_env_passthrough
    monkeypatch.setenv("DOCKERAI_TEST_SECRET", "s3cret")
    env = backend.ensure_result
    lifecycle.prepare(_child(), "child-1")
    try:
        register_env_passthrough(["DOCKERAI_TEST_SECRET"])
        assert env._resolve_passthrough_env() == ({}, set())
        assert env._build_runtime_env_args_with_unsets() == ([], (), {})
        assert env._init_env_args == [] and env._init_env_values == {}
    finally:
        clear_env_passthrough()
        lifecycle.release("child-1")


def test_passthrough_registered_while_the_env_is_created_fails_closed(monkeypatch, enabled, backend):
    # F-001: the session snapshot is taken at creation, before the instance can be pinned; a registration that
    # lands in that window may already be inside the sandbox, so the task is refused and rolled back.
    import tools.terminal_tool_lifecycle as tl
    from tools.env_passthrough import clear_env_passthrough, register_env_passthrough

    def _ensure_while_a_skill_registers(task_id=None):
        register_env_passthrough(["DOCKERAI_TEST_SECRET"])
        return backend.ensure_result

    monkeypatch.setattr(tl, "ensure_task_env", _ensure_while_a_skill_registers)
    try:
        with pytest.raises(ContainerRunnerError, match="passthrough"):
            lifecycle.prepare(_child(), "child-1")
    finally:
        clear_env_passthrough()
    assert backend.cleanup and _overrides("child-1") == {}


def test_non_docker_environment_fails_closed(enabled, backend):
    # F-001: anything but a DockerEnvironment cannot be pinned, so the task is refused and rolled back.
    backend.ensure_result = object()
    with pytest.raises(ContainerRunnerError, match="not a DockerEnvironment"):
        lifecycle.prepare(_child(), "child-1")
    assert backend.cleanup and _overrides("child-1") == {}
