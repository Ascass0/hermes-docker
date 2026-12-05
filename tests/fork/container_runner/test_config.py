# F-001: scaffolding of config, contract and capacity (no Docker).
import dataclasses

import pytest

from hermes_cli.config_runtime_keys import is_runtime_read_key
from tools.container_runner import (
    AlwaysGrant, ContractError, contract_from_config, is_enabled, load_runner_config,
)

DIGEST = "img@sha256:" + "ab" * 32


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
    _patch_section(monkeypatch, {"container_runner": {"image": DIGEST}})
    c = contract_from_config(load_runner_config())
    assert (c.image, c.network, c.mounts, c.engine, c.runtime) == (DIGEST, "none", (), "local", "default")
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.network = "bridge"


# unit: tools.container_runner (config)
def test_always_grant_grants_and_releases():
    cap = AlwaysGrant()
    permit = cap.acquire("agent", "local", weight=2)
    assert permit is not None
    cap.release(permit)
