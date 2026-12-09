from tests.fork.evals.helpers import inspect_container, new_sandbox, sh

# F-001: the agent's secrets never reach the sandbox.

FAKE = "fork-eval-fake-secret-0123456789"


def test_secret_in_agent_environment_is_absent_in_container_and_exec(eval_image, socket_proxy, monkeypatch):
    # verifies: F-001/AC-05
    monkeypatch.setenv("FORK_EVAL_API_KEY", FAKE)
    monkeypatch.setenv("OPENAI_API_KEY", FAKE)
    sandbox = new_sandbox(eval_image, docker_host=socket_proxy, task_id="secrets")
    try:
        env_out = sh(sandbox, "env").stdout
        assert FAKE not in env_out
        assert "FORK_EVAL_API_KEY" not in env_out
        assert "OPENAI_API_KEY" not in env_out
        direct = sandbox.exec(["env"], timeout=30).stdout
        assert FAKE not in direct
        assert FAKE not in sh(sandbox, "cat /proc/1/environ | tr '\\0' '\\n'").stdout
        assert FAKE not in "".join(inspect_container(sandbox.container_id)["Config"]["Env"] or [])
    finally:
        sandbox.destroy()
