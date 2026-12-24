# F-001: scaffolding of config, contract and capacity (no Docker).
import dataclasses

import pytest

from hermes_cli.config_runtime_keys import is_runtime_read_key
from tools.container_runner import (
    AlwaysGrant, ContractError, contract_from_config, is_enabled, load_runner_config,
)

DIGEST = "img@sha256:" + "ab" * 32
HOST = "unix:///run/container-runner/proxy.sock"


def _patch_section(monkeypatch, section):
    monkeypatch.setattr("tools.delegate_tool_config._load_config", lambda: section)


# unit: tools.container_runner (config)
def test_flag_is_false_by_default(monkeypatch):
    _patch_section(monkeypatch, {})
    assert is_enabled() is False


# unit: tools.container_runner (config)
def test_flag_and_subkeys_are_registered_runtime_keys():
    assert is_runtime_read_key(["delegation", "container_runner", "enabled"])
    assert is_runtime_read_key(["delegation", "container_runner", "image"])


# unit: tools.container_runner (config)
def test_defaults(monkeypatch):
    _patch_section(monkeypatch, {})
    cfg = load_runner_config()
    assert (cfg["cpus"], cfg["memory"], cfg["pids_limit"], cfg["timeout_seconds"]) == (1, "1g", 256, 600)
    assert cfg["image"] is None


# unit: tools.container_runner (config)
def test_configured_values_override_and_unknown_keys_are_dropped(monkeypatch):
    _patch_section(monkeypatch, {"container_runner": {"enabled": True, "cpus": 2, "bogus": 1}})
    cfg = load_runner_config()
    assert cfg["enabled"] is True and cfg["cpus"] == 2 and "bogus" not in cfg


# unit: tools.container_runner (config)
@pytest.mark.parametrize("image", [None, "", "img:latest", "img@sha256:abc", "img@sha256:" + "AB" * 32])
def test_missing_or_undigested_image_fails(monkeypatch, image):
    _patch_section(monkeypatch, {"container_runner": {"image": image}})
    with pytest.raises(ContractError):
        contract_from_config(load_runner_config())


# unit: tools.container_runner (config)
def test_valid_digest_builds_closed_contract(monkeypatch):
    _patch_section(monkeypatch, {"container_runner": {"image": DIGEST, "docker_host": HOST}})
    c = contract_from_config(load_runner_config())
    assert (c.image, c.network, c.engine, c.runtime) == (DIGEST, "none", "local", "default")
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.network = "bridge"


# unit: tools.container_runner (config)
def test_always_grant_grants_and_releases():
    cap = AlwaysGrant()
    permit = cap.acquire("agent", "local", weight=2)
    assert permit == ("agent", "local", 2)
    cap.release(permit)


_INVALID_LIMITS = [
    ("cpus", 0), ("cpus", -1), ("cpus", True), ("cpus", "2"), ("cpus", None),
    ("memory", "lots"), ("memory", ""), ("memory", 512), ("memory", "1 g"), ("memory", "-1g"),
    ("pids_limit", 0), ("pids_limit", True), ("pids_limit", 1.5), ("pids_limit", "9"),
    ("timeout_seconds", 0), ("timeout_seconds", False), ("timeout_seconds", None),
]


# unit: tools.container_runner (config)
@pytest.mark.parametrize("key, value", _INVALID_LIMITS)
def test_invalid_limits_fail_with_a_clear_error(monkeypatch, key, value):
    _patch_section(monkeypatch, {"container_runner": {"image": DIGEST, "docker_host": HOST, key: value}})
    with pytest.raises(ContractError, match=key):
        contract_from_config(load_runner_config())


# unit: tools.container_runner (config)
@pytest.mark.parametrize("memory", ["512m", "1G", "1.5gb", "1024", "64KB"])
def test_valid_memory_formats_are_accepted(monkeypatch, memory):
    _patch_section(monkeypatch, {"container_runner": {"image": DIGEST, "docker_host": HOST, "memory": memory}})
    assert contract_from_config(load_runner_config()).memory == memory


# verifies: F-001/AC-07
@pytest.mark.parametrize("value", ["true", 1, "yes"])
def test_a_non_boolean_flag_fails_loudly_instead_of_disabling_silently(monkeypatch, value):
    from tools.container_runner.config import ConfigError
    _patch_section(monkeypatch, {"container_runner": {"enabled": value}})
    with pytest.raises(ConfigError, match="enabled must be true or false"):
        is_enabled()


# verifies: F-001/AC-13
def test_docker_host_has_no_default_and_is_required(monkeypatch):
    _patch_section(monkeypatch, {"container_runner": {"image": DIGEST}})
    cfg = load_runner_config()
    assert cfg["docker_host"] is None
    with pytest.raises(ContractError, match="docker_host"):
        contract_from_config(cfg)
