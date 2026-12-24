# F-001: delegation hooks of the container runner through upstream's real _run_single_child, without Docker.
import contextlib
import functools
import json
import sys
import threading
from types import SimpleNamespace

import pytest
from agent.subagents import spawn

from tools import terminal_tool as tt
from tools.connectors.gateway import files
from tools.connectors.gateway.errors import ToolGatewayError
from tools.container_runner import hooks, lifecycle, reaper, registry
from tools.user_device.dispatch import device_dispatch
from terminal_backends.terminal_scope import TerminalPolicyRefusal, get_terminal_scope, reset_terminal_scope, set_terminal_scope

from tests.fork.container_runner.test_lifecycle import FakeCapacity, FakeDocker

DIGEST = "img@sha256:" + "ab" * 32
HOST = "unix:///run/container-runner/proxy.sock"
HEAVY_MODULES = ("tools.container_runner.lifecycle", "tools.container_runner.sandbox",
                 "tools.container_runner.policy", "tools.container_runner.reaper",
                 "tools.container_runner.docker_cli")


class Child:
    """Child agent double: ``body(task_id)`` is its conversation."""

    def __init__(self, body=None):
        self.tool_progress_callback = None
        self._credential_pool = None
        self._delegate_saved_tool_names = []
        self._delegate_role = "leaf"
        self._delegate_depth = 1
        self._subagent_id = None
        self.model = "test-model"
        self.session_prompt_tokens = 0
        self.session_completion_tokens = 0
        self.session_estimated_cost_usd = 0.0
        self.session_cost_status = "unknown"
        self.body = body or (lambda task_id: None)
        self.seen = {}
        self.closed = threading.Event()

    def run_conversation(self, *, task_id, **_kwargs):
        self.seen["task_id"] = task_id
        self.seen["scope"] = get_terminal_scope()
        self.seen["output"] = self.body(task_id)
        return {"final_response": "done", "completed": True, "api_calls": 1, "messages": []}

    def hard_interrupt(self, _reason=None):
        self.seen["interrupted"] = True

    def get_activity_summary(self):
        return {"api_call_count": 1}

    def close(self):
        self.closed.set()


def _parent():
    return SimpleNamespace(session_id="parent", _current_task_id="parent-task", _active_children=[],
                           _active_children_lock=threading.Lock())


def _run(child):
    return spawn._run_single_child(task_index=0, goal="g", child=child, parent_agent=_parent())


def _sandbox_names(docker):
    return [a.removeprefix("--name=") for call in docker.calls if call[0] == "run"
            for a in call if a.startswith("--name=")]


@pytest.fixture
def runner_config(monkeypatch):
    section = {"container_runner": {"enabled": True, "image": DIGEST, "docker_host": HOST}}
    monkeypatch.setattr("agent.subagents.config._load_config", lambda: section)
    monkeypatch.setattr("agent.subagents.config._get_worktree_isolation", lambda: False)
    monkeypatch.setattr("hermes_cli.config.load_config_readonly", lambda: {})
    return section["container_runner"]


@pytest.fixture
def docker(monkeypatch):
    fake = FakeDocker()
    monkeypatch.setattr(lifecycle, "create_sandbox", functools.partial(lifecycle.create_sandbox, run=fake))
    return fake


@pytest.fixture
def capacity(monkeypatch):
    fake = FakeCapacity()
    monkeypatch.setattr(hooks, "_CAPACITY", fake)
    return fake


@pytest.fixture
def reaper_starts(monkeypatch):
    calls = []
    monkeypatch.setattr(reaper, "ensure_reaper_started", lambda agent, **kw: calls.append((agent, kw)))
    return calls


@pytest.fixture(autouse=True)
def provider_registration():
    from agent import terminal_env_registry
    yield
    if hooks._provider is not None:
        terminal_env_registry.restore_registration("container_runner_sandbox", hooks._provider, None)
        hooks._provider = None


@pytest.fixture
def enabled(runner_config, docker, capacity, reaper_starts):
    return SimpleNamespace(docker=docker, capacity=capacity, reaper_starts=reaper_starts)


def _assert_released(env, child):
    names = _sandbox_names(env.docker)
    assert len(names) == 1
    assert ["rm", "-f", names[0]] in env.docker.calls
    assert env.capacity.released == env.capacity.acquired and len(env.capacity.acquired) == 1
    assert names[0].removeprefix("container-runner-") not in registry.active_ids()
    assert hooks._bindings == {}
    assert tt.resolve_task_overrides(child.seen.get("task_id", "")) == {}
    assert get_terminal_scope() is None


# ── AC-01: flag off ──────────────────────────────────────────────────────────

def test_flag_off_hooks_are_inert_and_the_entry_matches_upstream(monkeypatch):
    # verifies: F-001/AC-01
    monkeypatch.setattr("agent.subagents.config._load_config", lambda: {})
    for name in HEAVY_MODULES:
        monkeypatch.delitem(sys.modules, name, raising=False)
    docker_calls = []
    monkeypatch.setattr("terminal_backends.docker.find_docker", lambda: docker_calls.append(1))
    overrides_before = dict(tt._task_env_overrides)
    threads_before = {t.name for t in threading.enumerate()}

    child = Child(body=lambda task_id: dict(tt._task_env_overrides))
    entry = _run(child)

    assert entry["status"] == "completed"
    assert child.seen["scope"] is None and child.seen["output"] == overrides_before
    assert dict(tt._task_env_overrides) == overrides_before
    assert docker_calls == [] and hooks._bindings == {} and hooks._provider is None
    assert not any(name in sys.modules for name in HEAVY_MODULES)
    assert "container-runner-reaper" not in {t.name for t in threading.enumerate()} - threads_before

    for name in ("bind_child_sandbox", "release_child_sandbox"):
        monkeypatch.setattr(hooks, name, lambda run: None)
    upstream = _run(Child(body=lambda task_id: dict(tt._task_env_overrides)))
    drop = ("duration_seconds",)
    assert {k: v for k, v in entry.items() if k not in drop} == {k: v for k, v in upstream.items() if k not in drop}


# ── Wiring: the child's terminal runs in its own sandbox ─────────────────────

# unit: tools.container_runner (hooks)
def test_child_terminal_commands_run_in_its_sandbox_and_nowhere_else(enabled):
    child = Child(body=lambda task_id: json.loads(tt.terminal_tool(command="echo from-child", task_id=task_id)))
    entry = _run(child)

    assert entry["status"] == "completed"
    assert child.seen["output"]["exit_code"] == 0
    execs = [call for call in enabled.docker.calls if call[0] == "exec"]
    assert any("echo from-child" in call[-1] for call in execs)
    assert all(call[3] == "f" * 64 for call in execs)
    assert len(enabled.reaper_starts) == 1
    _assert_released(enabled, child)


# ── AC-03: destroyed and permit released on every path ──────────────────────

def test_success_destroys_the_sandbox_and_releases_the_permit(enabled):
    # verifies: F-001/AC-03
    child = Child()
    assert _run(child)["status"] == "completed"
    _assert_released(enabled, child)


def test_error_destroys_the_sandbox_and_releases_the_permit(enabled):
    # verifies: F-001/AC-03
    def boom(task_id):
        raise RuntimeError("child failed")
    child = Child(body=boom)
    assert _run(child)["status"] == "error"
    _assert_released(enabled, child)


def test_cancellation_destroys_the_sandbox_and_releases_the_permit(enabled):
    # verifies: F-001/AC-03
    def cancelled(task_id):
        raise KeyboardInterrupt
    child = Child(body=cancelled)
    with pytest.raises(KeyboardInterrupt):
        _run(child)
    _assert_released(enabled, child)


def test_timeout_destroys_the_sandbox_and_releases_the_permit(enabled, monkeypatch):
    # verifies: F-001/AC-03
    started, finish = threading.Event(), threading.Event()

    def stuck(task_id):
        started.set()
        assert finish.wait(timeout=30)
    child = Child(body=stuck)
    _arm_timeout(monkeypatch, started)
    try:
        assert _run(child)["status"] == "timeout"
        _assert_released(enabled, child)
    finally:
        finish.set()


def _arm_timeout(monkeypatch, started):
    from agent.daemon_pool import DaemonThreadPoolExecutor
    submit = DaemonThreadPoolExecutor.submit

    def submit_started(executor, *args, **kwargs):
        future = submit(executor, *args, **kwargs)
        assert started.wait(timeout=10)
        return future
    monkeypatch.setattr(DaemonThreadPoolExecutor, "submit", submit_started)
    monkeypatch.setattr("agent.subagents.child_run._get_child_timeout", lambda: 0.05)


def test_release_is_idempotent_and_never_raises(enabled, monkeypatch):
    # verifies: F-001/AC-03
    child = Child()
    run = SimpleNamespace(child=child, child_task_id="t-idem")
    hooks.bind_child_sandbox(run)
    sandbox = hooks._bindings["t-idem"].sandbox
    monkeypatch.setattr(sandbox, "destroy", lambda: (_ for _ in ()).throw(lifecycle.SandboxError("rm failed")))
    hooks.release_child_sandbox(run)
    hooks.release_child_sandbox(run)
    assert hooks._bindings == {} and get_terminal_scope() is None
    assert tt.resolve_task_overrides("t-idem") == {}


# ── AC-09: no container when the policy cannot hold ─────────────────────────

def _assert_failed_without_container(entry, env, child):
    assert entry["status"] == "error"
    assert "run" not in env.docker.verbs() and env.capacity.acquired == [] and env.reaper_starts == []
    assert "task_id" not in child.seen
    assert hooks._bindings == {} and get_terminal_scope() is None


def test_unresolvable_agent_policy_fails_without_a_container(enabled):
    # verifies: F-001/AC-09
    token = set_terminal_scope(TerminalPolicyRefusal("cannot parse config.yaml"))
    try:
        child = Child()
        entry = _run(child)
        assert isinstance(get_terminal_scope(), TerminalPolicyRefusal)
    finally:
        reset_terminal_scope(token)
    _assert_failed_without_container(entry, enabled, child)
    assert "terminal policy" in entry["error"]


@pytest.mark.parametrize("setting", ["routed", "worktree", "proxy"])
def test_child_whose_policy_would_be_replaced_fails_without_a_container(enabled, monkeypatch, tmp_path, setting):
    # verifies: F-001/AC-09
    child = Child()
    if setting == "routed":
        child._delegate_profile_home = tmp_path / "profiles" / "other"
        monkeypatch.setattr("agent.subagents.routes.delegated_profile_scope", _null_scope)
    elif setting == "worktree":
        monkeypatch.setattr("agent.subagents.config._get_worktree_isolation", lambda: True)
        monkeypatch.setattr("agent.subagents.child_run._create_isolated_worktree", lambda *a: None)
    else:
        monkeypatch.setattr("hermes_cli.config.load_config_readonly", lambda: {"proxy": {"enabled": True}})
    _assert_failed_without_container(_run(child), enabled, child)


def _null_scope(home):
    import contextlib
    return contextlib.nullcontext()


@pytest.mark.parametrize("image", [None, "img:latest"])
def test_configuration_error_fails_without_a_container(enabled, runner_config, image):
    # verifies: F-001/AC-09
    runner_config["image"] = image
    child = Child()
    entry = _run(child)
    _assert_failed_without_container(entry, enabled, child)
    assert "delegation.container_runner.image" in entry["error"]


@pytest.mark.parametrize("host", [None, "tcp://proxy:2375", "unix:///var/run/docker.sock"])
def test_bad_docker_endpoint_fails_without_a_container(enabled, runner_config, host):
    # verifies: F-001/FM-06
    runner_config["docker_host"] = host
    child = Child()
    entry = _run(child)
    _assert_failed_without_container(entry, enabled, child)
    assert "delegation.container_runner.docker_host" in entry["error"]


def test_reaper_and_sandbox_use_the_contract_endpoint(enabled):
    # verifies: F-001/AC-13
    child = Child()
    _run(child)
    (agent, kwargs), = enabled.reaper_starts
    assert kwargs["run"].keywords == {"host": HOST}


@pytest.mark.parametrize("category, setup", [("ContractError", "image"), ("PolicyError", "policy")])
def test_rejection_is_logged_with_task_id_and_category(enabled, runner_config, caplog, category, setup):
    # verifies: F-001/AC-09
    runner_config["image"] = None if setup == "image" else runner_config["image"]
    token = set_terminal_scope(TerminalPolicyRefusal("cannot parse config.yaml")) if setup == "policy" else None
    try:
        with caplog.at_level("ERROR", logger="tools.container_runner.hooks"):
            child = Child()
            _run(child)
    finally:
        if token is not None:
            reset_terminal_scope(token)
    record = next(r for r in caplog.records if "child rejected" in r.getMessage())
    assert category in record.getMessage() and "task_id=" in record.getMessage()


# ── AC-10: a straggler worker after the timeout ─────────────────────────────

def test_timed_out_worker_cannot_recreate_or_run_anything(enabled, monkeypatch):
    # verifies: F-001/AC-10
    started, released, done = threading.Event(), threading.Event(), threading.Event()
    late = {}

    def straggler(task_id):
        started.set()
        assert released.wait(timeout=30)
        late["terminal"] = json.loads(tt.terminal_tool(command="echo late", task_id=task_id))
        with pytest.raises(Exception) as caught:
            tt._get_env_config()
        late["config_error"] = caught.value
        done.set()
    child = Child(body=straggler)
    _arm_timeout(monkeypatch, started)

    assert _run(child)["status"] == "timeout"
    verbs_at_release = enabled.docker.verbs()
    released.set()
    assert done.wait(timeout=30)

    assert isinstance(late["config_error"], lifecycle.SandboxClosed)
    assert late["terminal"].get("exit_code") != 0
    assert enabled.docker.verbs() == verbs_at_release
    assert verbs_at_release.count("run") == 1
    _assert_released(enabled, child)


def test_worker_that_read_the_policy_before_poisoning_cannot_run_or_recreate(enabled):
    # verifies: F-001/AC-10
    read_policy, poisoned = threading.Barrier(2), threading.Event()
    outcome = {}
    run = SimpleNamespace(child=Child(), child_task_id="t-race")
    hooks.bind_child_sandbox(run)
    binding = hooks._bindings["t-race"]
    terminal_policy = get_terminal_scope()
    env = terminal_policy.environment("t-race")
    provider = hooks._provider

    def worker():
        token = set_terminal_scope(terminal_policy)
        try:
            outcome["backend"] = terminal_policy["TERMINAL_ENV"]
            read_policy.wait(timeout=30)
            assert poisoned.wait(timeout=30)
            for name, attempt in (("execute", lambda: env.execute("echo late")),
                                  ("create", lambda: provider.create_environment(cwd="/work", timeout=5,
                                                                                 task_id="t-race"))):
                try:
                    outcome[name] = attempt()
                except lifecycle.SandboxClosed as exc:
                    outcome[name] = exc
        finally:
            reset_terminal_scope(token)

    thread = threading.Thread(target=worker)
    thread.start()
    read_policy.wait(timeout=30)
    verbs_before = enabled.docker.verbs()
    hooks.release_child_sandbox(run)
    poisoned.set()
    thread.join(timeout=30)

    assert outcome["backend"] == "container_runner_sandbox"
    assert isinstance(outcome["create"], lifecycle.SandboxClosed)
    assert isinstance(outcome["execute"], lifecycle.SandboxClosed), outcome["execute"]
    new_verbs = enabled.docker.verbs()[len(verbs_before):]
    assert new_verbs == ["rm"]
    assert binding.sandbox.closed


def test_release_never_raises_even_when_closing_the_policy_fails(enabled, monkeypatch, caplog):
    # verifies: F-001/AC-03
    child = Child()
    run = SimpleNamespace(child=child, child_task_id="t-close")
    hooks.bind_child_sandbox(run)
    binding = hooks._bindings["t-close"]
    monkeypatch.setattr(binding.policy, "close", lambda: (_ for _ in ()).throw(RuntimeError("close broke")))
    hooks.release_child_sandbox(run)
    assert hooks._bindings == {} and "release failed task_id=t-close" in caplog.text
    monkeypatch.undo()
    binding.policy.close()
    hooks._release(binding)


def test_a_duplicate_bind_is_logged_and_rejected(enabled, caplog):
    # verifies: F-001/AC-09
    run = SimpleNamespace(child=Child(), child_task_id="t-dup")
    hooks.bind_child_sandbox(run)
    with pytest.raises(Exception, match="already has a sandbox"):
        hooks.bind_child_sandbox(run)
    assert "child rejected task_id=t-dup" in caplog.text
    hooks.release_child_sandbox(run)


# ── AC-15: a sandboxed child cannot reach another device ────────────────────

def _device_call(task_id, device):
    ran = []
    args = {"command": "id", **({} if device is None else {"device": device})}
    result = device_dispatch("terminal", args, {"task_id": task_id}, None, lambda a, k: ran.append(a) or "ran")
    return ran, result


@pytest.mark.parametrize("device", ["user", "ssh-machine-1"])
def test_child_cannot_run_on_another_device(enabled, device):
    # verifies: F-001/AC-15
    seen = {}
    assert _run(Child(lambda task_id: seen.update(call=_device_call(task_id, device))))["status"] == "completed"
    ran, result = seen["call"]
    assert ran == [] and "container" in json.loads(result)["error"]


@pytest.mark.parametrize("device", [None, "agent"])
def test_child_keeps_running_in_its_own_sandbox(enabled, device):
    # verifies: F-001/AC-15
    seen = {}
    _run(Child(lambda task_id: seen.update(call=_device_call(task_id, device))))
    assert seen["call"] == ([{"command": "id"}], "ran")


def test_child_cannot_transfer_connector_files_to_the_user_device(enabled, monkeypatch):
    # verifies: F-001/AC-15
    seen = {}
    spec = SimpleNamespace(properties={}, schema={}, add_target=False)
    monkeypatch.setattr(files, "_schema", lambda client, plan: spec)

    def transfer(task_id):
        plan = SimpleNamespace(arguments={"device": "user", "path": "/etc/hosts"}, name="drive_upload")
        with contextlib.ExitStack() as stack, pytest.raises(ToolGatewayError, match="container") as refused:
            files.prepare(None, plan, task_id, stack)
        seen["refused"] = refused

    _run(Child(transfer))
    assert "refused" in seen
