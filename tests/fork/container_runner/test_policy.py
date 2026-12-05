# F-001: terminal policy of a sandboxed child (FM-03, FM-04, FM-05), without Docker.
import subprocess
from types import SimpleNamespace

import pytest

from tools.container_runner import policy as pol
from tools.container_runner.docker_args import WORKDIR
from tools.container_runner.lifecycle import Sandbox, SandboxClosed
from tools.container_runner.sandbox import ContainerEnvironment
from tools.terminal_scope import (
    TerminalPolicyRefusal, TerminalPolicyUnavailable, reset_terminal_scope, set_terminal_scope, terminal_env,
)

CONTAINER_ID = "c" * 64
SID = "c" * 32


class Capacity:
    def __init__(self):
        self.released = []

    def acquire(self, agent, engine, weight=1):
        return "permit"

    def release(self, permit):
        self.released.append(permit)


class Docker:
    def __init__(self):
        self.calls = []

    def __call__(self, args, *, timeout, runner=None):
        self.calls.append(list(args))
        return subprocess.CompletedProcess(args, 0, "", "")

    def verbs(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def no_overrides(monkeypatch):
    import tools.delegate_tool as dt
    monkeypatch.setattr(dt, "_get_worktree_isolation", lambda: False)
    monkeypatch.setattr("hermes_cli.config.load_config_readonly", lambda: {})


@pytest.fixture
def scope():
    tokens = []

    def install(mapping):
        tokens.append(set_terminal_scope(mapping))
    yield install
    for token in reversed(tokens):
        reset_terminal_scope(token)


def _child(home=None):
    return SimpleNamespace(_delegate_profile_home=home)


def _environment():
    docker = Docker()
    sandbox = Sandbox(CONTAINER_ID, SID, permit="permit", capacity=Capacity(), run=docker)
    return ContainerEnvironment(sandbox, timeout=30, owns_sandbox=False), sandbox, docker


# unit: tools.container_runner (policy)
def test_child_policy_forces_the_sandbox_backend_and_inherits_only_the_timeout(no_overrides, scope):
    scope({"TERMINAL_ENV": "local", "TERMINAL_TIMEOUT": "42", "TERMINAL_DOCKER_VOLUMES": '["/:/host"]'})
    built = pol.build_child_policy(_child())
    assert dict(built) == {"TERMINAL_ENV": pol.BACKEND_NAME, "TERMINAL_CWD": WORKDIR, "TERMINAL_TIMEOUT": "42"}


# unit: tools.container_runner (policy)
def test_child_policy_reads_the_process_env_when_no_scope_is_bound(no_overrides, monkeypatch):
    monkeypatch.setenv("TERMINAL_TIMEOUT", "7")
    assert pol.build_child_policy(_child())["TERMINAL_TIMEOUT"] == "7"


def test_refusal_scope_fails_closed(no_overrides, scope):
    # verifies: F-001/AC-09
    scope(TerminalPolicyRefusal("cannot parse config.yaml"))
    with pytest.raises(pol.PolicyError, match="unavailable"):
        pol.build_child_policy(_child())


def test_closed_parent_policy_cannot_be_resolved(no_overrides, scope):
    # verifies: F-001/AC-09
    closed = pol.ChildPolicy({"TERMINAL_ENV": pol.BACKEND_NAME})
    closed.close()
    scope(closed)
    with pytest.raises(pol.PolicyError, match="cannot be resolved"):
        pol.build_child_policy(_child())


def test_profile_routed_child_fails_closed(no_overrides, tmp_path):
    # verifies: F-001/AC-09
    with pytest.raises(pol.PolicyError, match="profile-routed"):
        pol.build_child_policy(_child(home=tmp_path / "profiles" / "other"))


# unit: tools.container_runner (policy)
def test_route_to_the_running_profile_is_not_a_reroute(no_overrides):
    from hermes_constants import get_hermes_home
    assert pol.build_child_policy(_child(home=get_hermes_home()))["TERMINAL_ENV"] == pol.BACKEND_NAME


def test_worktree_isolation_fails_closed(no_overrides, monkeypatch):
    # verifies: F-001/AC-09
    import tools.delegate_tool as dt
    monkeypatch.setattr(dt, "_get_worktree_isolation", lambda: True)
    with pytest.raises(pol.PolicyError, match="worktree_isolation"):
        pol.build_child_policy(_child())


def test_proxy_enabled_fails_closed(no_overrides, monkeypatch):
    # verifies: F-001/AC-09
    monkeypatch.setattr("hermes_cli.config.load_config_readonly", lambda: {"proxy": {"enabled": True}})
    with pytest.raises(pol.PolicyError, match="proxy.enabled"):
        pol.build_child_policy(_child())


def test_unreadable_proxy_config_fails_closed(no_overrides, monkeypatch):
    # verifies: F-001/AC-09
    def broken():
        raise OSError("unreadable")
    monkeypatch.setattr("hermes_cli.config.load_config_readonly", broken)
    with pytest.raises(pol.PolicyError, match="proxy"):
        pol.build_child_policy(_child())


def test_closed_policy_poisons_every_read_through_upstream(scope):
    # verifies: F-001/AC-10
    child_policy = pol.ChildPolicy({"TERMINAL_ENV": pol.BACKEND_NAME})
    scope(child_policy)
    assert terminal_env("TERMINAL_ENV") == pol.BACKEND_NAME
    child_policy.close()
    for read in (lambda: terminal_env("TERMINAL_ENV"), lambda: dict(child_policy), lambda: len(child_policy),
                 lambda: "TERMINAL_ENV" in child_policy):
        with pytest.raises(pol.PolicyClosed):
            read()


# unit: tools.container_runner (policy)
def test_policy_closed_is_both_a_sandbox_and_a_policy_signal():
    assert issubclass(pol.PolicyClosed, SandboxClosed)
    assert issubclass(pol.PolicyClosed, TerminalPolicyUnavailable)


# unit: tools.container_runner (policy)
def test_provider_hands_back_the_bound_environment_and_records_its_cache_key(scope):
    env, _, docker = _environment()
    child_policy = pol.ChildPolicy({})
    child_policy.bind(env)
    scope(child_policy)
    provider = pol.SandboxTerminalProvider()
    assert provider.is_available()
    assert provider.create_environment(cwd=WORKDIR, timeout=5, task_id="k1") is env
    assert provider.create_environment(cwd=WORKDIR, timeout=5, task_id="k2") is env
    assert child_policy.close() == {"k1", "k2"}
    assert not provider.is_available()
    assert "run" not in docker.verbs()


def test_provider_never_creates_without_an_open_bound_policy(scope):
    # verifies: F-001/AC-10
    provider = pol.SandboxTerminalProvider()
    assert not provider.is_available()
    with pytest.raises(SandboxClosed):
        provider.create_environment(cwd=WORKDIR, timeout=5, task_id="k")
    unbound = pol.ChildPolicy({})
    scope(unbound)
    with pytest.raises(SandboxClosed):
        provider.create_environment(cwd=WORKDIR, timeout=5, task_id="k")
    env, _, docker = _environment()
    unbound.bind(env)
    unbound.close()
    with pytest.raises(SandboxClosed):
        provider.create_environment(cwd=WORKDIR, timeout=5, task_id="k")
    with pytest.raises(SandboxClosed):
        unbound.bind(env)
    assert "run" not in docker.verbs()


# unit: tools.container_runner (policy)
def test_terminal_cache_cleanup_does_not_destroy_the_task_sandbox():
    env, sandbox, docker = _environment()
    env.cleanup()
    assert not sandbox.closed and "rm" not in docker.verbs()
    sandbox.destroy()
