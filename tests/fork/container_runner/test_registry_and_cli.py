import subprocess

import pytest

from tools.container_runner import docker_cli, registry


# unit: tools.container_runner (registry and docker_cli)
def test_registry_tracks_active_sandboxes():
    registry.register("a" * 32)
    assert "a" * 32 in registry.active_ids()
    registry.unregister("a" * 32)
    registry.unregister("a" * 32)
    assert "a" * 32 not in registry.active_ids()


# unit: tools.container_runner (registry and docker_cli)
def test_docker_cli_env_keeps_only_what_the_cli_needs(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-secret")
    monkeypatch.setenv("DOCKER_HOST", "unix:///run/docker.sock")
    env = docker_cli.docker_env()
    assert "OPENAI_API_KEY" not in env
    assert env["DOCKER_HOST"] == "unix:///run/docker.sock"


# unit: tools.container_runner (registry and docker_cli)
def test_run_docker_passes_binary_args_and_minimal_env(monkeypatch):
    monkeypatch.setattr(docker_cli, "find_docker", lambda: "/usr/bin/docker")
    seen = {}

    def fake(cmd, **kwargs):
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    result = docker_cli.run_docker(["ps"], runner=fake)
    assert result.stdout == "ok"
    assert seen["cmd"] == ["/usr/bin/docker", "ps"]
    assert seen["kwargs"]["check"] is False and "OPENAI_API_KEY" not in seen["kwargs"]["env"]


# unit: tools.container_runner (registry and docker_cli)
def test_run_docker_without_cli_fails(monkeypatch):
    monkeypatch.setattr(docker_cli, "find_docker", lambda: None)
    with pytest.raises(docker_cli.DockerUnavailable):
        docker_cli.run_docker(["ps"])
